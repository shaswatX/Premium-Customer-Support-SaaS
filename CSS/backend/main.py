from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlmodel import SQLModel, Field, Relationship, Session, create_engine, select
from pydantic import BaseModel
from jose import JWTError, jwt
import hashlib
import smtplib
from email.mime.text import MIMEText

# ------------------ CONFIG ------------------

DATABASE_URL = "sqlite:///./tickets.db"
engine = create_engine(DATABASE_URL, echo=True)

JWT_SECRET_KEY = "CHANGE_THIS_TO_A_RANDOM_SECRET"
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 8  # 8 hours

# Email config (demo)
SMTP_HOST = "smtp.example.com"
SMTP_PORT = 587
SMTP_USER = "no-reply@example.com"
SMTP_PASSWORD = "your_smtp_password"
ALERT_EMAIL_TO = "admin@helpdesk.com"  # where SLA breach alerts go

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")

app = FastAPI(title="Customer Complaint & Ticket Prioritization API")


# ------------------ DB MODELS ------------------

class UserBase(SQLModel):
    name: str
    email: str


class User(UserBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    hashed_password: str
    is_admin: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)

    tickets: List["Ticket"] = Relationship(back_populates="user")


class UserCreate(UserBase):
    password: str


class UserRead(UserBase):
    id: int
    is_admin: bool
    created_at: datetime


class TicketBase(SQLModel):
    title: str
    issue_type: str
    description: str


class Ticket(TicketBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id")

    priority: str = Field(default="medium")   # low / medium / high / urgent
    status: str = Field(default="open")      # open / in_progress / resolved / closed
    notes: str = Field(default="")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    sla_due: Optional[datetime] = None
    sla_breach_notified: bool = Field(default=False)

    user: Optional[User] = Relationship(back_populates="tickets")


class TicketCreate(TicketBase):
    user_name: str
    user_email: str


class TicketRead(TicketBase):
    id: int
    user_id: int
    priority: str
    status: str
    notes: str
    created_at: datetime
    updated_at: datetime
    sla_due: Optional[datetime]


class TicketUpdateStatus(SQLModel):
    status: str


class TicketUpdateNotes(SQLModel):
    notes: str


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    email: Optional[str] = None


# ------------------ DB UTILS ------------------

def create_db_and_tables():
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session


# ------------------ AUTH UTILS ------------------

def get_password_hash(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return get_password_hash(plain_password) == hashed_password


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return encoded_jwt


def get_user_by_email(session: Session, email: str) -> Optional[User]:
    statement = select(User).where(User.email == email)
    return session.exec(statement).first()


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    session: Session = Depends(get_session),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
        token_data = TokenData(email=email)
    except JWTError:
        raise credentials_exception

    user = get_user_by_email(session, token_data.email)
    if user is None:
        raise credentials_exception
    return user


async def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return current_user


# ------------------ EMAIL UTILS ------------------

def send_email(to_email: str, subject: str, body: str):
    """Demo SMTP email sender. Configure SMTP_* constants to use."""
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = SMTP_USER
        msg["To"] = to_email

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(SMTP_USER, [to_email], msg.as_string())
    except Exception as e:
        print("Email sending failed:", e)


def check_and_send_sla_breach_alert(ticket: Ticket, session: Session):
    now = datetime.utcnow()
    if (
        ticket.sla_due
        and ticket.sla_due < now
        and ticket.status != "resolved"
        and not ticket.sla_breach_notified
    ):
        subject = f"SLA Breach Alert - Ticket #{ticket.id}"
        body = (
            f"Ticket #{ticket.id} ('{ticket.title}') has breached its SLA.\n\n"
            f"Priority: {ticket.priority}\n"
            f"Status: {ticket.status}\n"
            f"SLA Due: {ticket.sla_due}\n"
            f"Customer: {ticket.user.email if ticket.user else 'N/A'}"
        )
        send_email(ALERT_EMAIL_TO, subject, body)
        ticket.sla_breach_notified = True
        ticket.updated_at = datetime.utcnow()
        session.add(ticket)
        session.commit()


# ------------------ PRIORITY & SLA (RULE OR ML) ------------------

# Placeholder for ML model – plug in your sklearn Pipeline here if you want
ml_model = None  # you can load joblib model here


def assign_priority(issue_type: str, description: str) -> str:
    if ml_model is not None:
        text = issue_type + " " + description
        return ml_model.predict([text])[0]

    # fallback: simple rules
    issue_type_lower = issue_type.lower()
    desc = description.lower()

    if "outage" in issue_type_lower or "down" in issue_type_lower:
        priority = "urgent"
    elif "payment" in issue_type_lower or "billing" in issue_type_lower:
        priority = "high"
    elif "login" in issue_type_lower:
        priority = "high"
    else:
        priority = "medium"

    critical_keywords = ["all customers", "nationwide", "cannot login", "complete failure"]
    if any(k in desc for k in critical_keywords):
        if priority == "medium":
            priority = "high"
        elif priority == "high":
            priority = "urgent"

    return priority


def calculate_sla_due(priority: str) -> datetime:
    now = datetime.utcnow()
    if priority == "urgent":
        return now + timedelta(hours=2)
    elif priority == "high":
        return now + timedelta(hours=8)
    elif priority == "medium":
        return now + timedelta(hours=24)
    else:
        return now + timedelta(hours=72)


# ------------------ STARTUP ------------------

@app.on_event("startup")
def on_startup():
    create_db_and_tables()
    # Create default admin if not exists
    with Session(engine) as session:
        admin_email = "admin@helpdesk.com"
        admin = get_user_by_email(session, admin_email)
        if not admin:
            admin = User(
                name="Default Admin",
                email=admin_email,
                hashed_password=get_password_hash("admin123"),
                is_admin=True,
            )
            session.add(admin)
            session.commit()
            print("Created default admin: admin@helpdesk.com / admin123")


# ------------------ AUTH ROUTES ------------------

@app.post("/auth/token", response_model=Token)
def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: Session = Depends(get_session),
):
    user = get_user_by_email(session, form_data.username)
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.email}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}


# ------------------ TICKET ROUTES ------------------

@app.post("/tickets/", response_model=TicketRead)
def create_ticket(ticket_data: TicketCreate, session: Session = Depends(get_session)):
    # get or create user
    user = get_user_by_email(session, ticket_data.user_email)
    if not user:
        user = User(
            name=ticket_data.user_name,
            email=ticket_data.user_email,
            hashed_password=get_password_hash("dummy"),  # not used for login
            is_admin=False,
        )
        session.add(user)
        session.commit()
        session.refresh(user)

    priority = assign_priority(ticket_data.issue_type, ticket_data.description)
    sla_due = calculate_sla_due(priority)

    ticket = Ticket(
        title=ticket_data.title,
        issue_type=ticket_data.issue_type,
        description=ticket_data.description,
        user_id=user.id,
        priority=priority,
        sla_due=sla_due,
    )
    session.add(ticket)
    session.commit()
    session.refresh(ticket)
    return ticket


@app.get("/tickets/", response_model=List[TicketRead])
def list_tickets(
    status: Optional[str] = None,
    priority: Optional[str] = None,
    issue_type: Optional[str] = None,
    email: Optional[str] = None,
    session: Session = Depends(get_session),
    current_admin: User = Depends(get_current_admin),
):
    statement = select(Ticket)

    if status:
        statement = statement.where(Ticket.status == status)
    if priority:
        statement = statement.where(Ticket.priority == priority)
    if issue_type:
        statement = statement.where(Ticket.issue_type == issue_type)

    if email:
        user = get_user_by_email(session, email)
        if not user:
            return []
        statement = statement.where(Ticket.user_id == user.id)

    statement = statement.order_by(Ticket.created_at.desc())
    tickets = session.exec(statement).all()

    # Check SLA breaches and send alerts when needed
    for ticket in tickets:
        # Need user relationship loaded
        _ = ticket.user
        check_and_send_sla_breach_alert(ticket, session)

    return tickets


@app.patch("/tickets/{ticket_id}/status", response_model=TicketRead)
def update_ticket_status(
    ticket_id: int,
    payload: TicketUpdateStatus,
    session: Session = Depends(get_session),
    current_admin: User = Depends(get_current_admin),
):
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    ticket.status = payload.status
    ticket.updated_at = datetime.utcnow()
    session.add(ticket)
    session.commit()
    session.refresh(ticket)
    return ticket


@app.patch("/tickets/{ticket_id}/notes", response_model=TicketRead)
def update_ticket_notes(
    ticket_id: int,
    payload: TicketUpdateNotes,
    session: Session = Depends(get_session),
    current_admin: User = Depends(get_current_admin),
):
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    ticket.notes = payload.notes
    ticket.updated_at = datetime.utcnow()
    session.add(ticket)
    session.commit()
    session.refresh(ticket)
    return ticket
