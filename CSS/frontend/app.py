import requests
import streamlit as st
from datetime import datetime

API_URL = "http://127.0.0.1:8000"

st.set_page_config(page_title="Premium Helpdesk SaaS", layout="wide")

# ------------------ SOFT PREMIUM GLASSMORPHISM UI ------------------
st.markdown("""
<style>

    /* SOFT PREMIUM BACKGROUND */
    body, .stApp {
        background: linear-gradient(135deg, #eef2f3, #8e9eab);
        background-attachment: fixed;
        font-family: 'Inter', sans-serif;
        color: #000;
    }

    .main { background: transparent !important; }

    /* GLASS CARD */
    .ticket-card {
        background: rgba(255, 255, 255, 0.20);
        backdrop-filter: blur(20px) saturate(200%);
        -webkit-backdrop-filter: blur(20px) saturate(200%);
        border-radius: 16px;
        padding: 1.2rem;
        margin-bottom: 1rem;
        border: 1px solid rgba(255,255,255,0.35);
        box-shadow: 0 10px 25px rgba(0,0,0,0.25);
        transition: 0.25s ease;
    }
    .ticket-card:hover {
        transform: translateY(-4px);
        box-shadow: 0 14px 40px rgba(0,0,0,0.35);
    }

    /* PRIORITY BADGES */
    .priority-badge {
        padding: 6px 12px;
        border-radius: 20px;
        font-weight: 700;
        color: #fff;
    }
    .priority-urgent { background: linear-gradient(90deg,#ff0844,#ff4b2b); }
    .priority-high { background: linear-gradient(90deg,#f12711,#f5af19); }
    .priority-medium { background: linear-gradient(90deg,#00c6ff,#0072ff); }
    .priority-low { background: linear-gradient(90deg,#56ab2f,#a8e063); }

    /* SLA BADGES */
    .sla-badge {
        padding: 4px 10px;
        border-radius: 14px;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .sla-green { background: rgba(50,255,150,0.45); }
    .sla-yellow { background: rgba(255,220,0,0.45); }
    .sla-red { background: rgba(255,40,40,0.55); color:#fff; }

    /* INPUT FIELDS GLASS STYLE */
    input, textarea, select {
        background: rgba(255,255,255,0.35) !important;
        border-radius: 12px !important;
        border: 1px solid rgba(255,255,255,0.40) !important;
        color: #000 !important;
        font-weight: 500 !important;
        backdrop-filter: blur(12px) !important;
    }

    /* BUTTON STYLE */
    .stButton>button {
        background: linear-gradient(90deg,#4b6cb7,#182848);
        padding: 9px 20px;
        border-radius: 12px;
        font-weight: 700;
        color: #fff;
        border: none;
        transition: 0.25s;
    }
    .stButton>button:hover {
        transform: translateY(-3px);
        background: linear-gradient(90deg,#182848,#4b6cb7);
        box-shadow: 0 6px 15px rgba(0,0,0,0.3);
    }

</style>
""", unsafe_allow_html=True)

# ------------------ SESSION ------------------
if "token" not in st.session_state:
    st.session_state.token = None

# ------------------ API HELPERS ------------------
def headers():
    return {"Authorization": f"Bearer {st.session_state.token}"} if st.session_state.token else {}

def api_get(url, params=None):
    return requests.get(API_URL + url, params=params, headers=headers())

def api_post(url, json=None, data=None):
    return requests.post(API_URL + url, json=json, data=data, headers=headers())

def api_patch(url, json=None):
    return requests.patch(API_URL + url, json=json, headers=headers())

# ------------------ TABS ------------------
tab_submit, tab_admin = st.tabs(["📝 Submit Ticket", "🛡 Admin Dashboard"])

# =======================================================
#                     SUBMIT TICKET
# =======================================================
with tab_submit:
    st.title("🎫 Submit a Ticket")

    with st.form("ticket_form"):
        name = st.text_input("Your Name")
        email = st.text_input("Your Email")
        issue_type = st.selectbox("Issue Type", [
            "Telecom Outage","Billing Issue","Login Issue",
            "Performance Issue","Feature Request","Other"
        ])
        title = st.text_input("Title")
        description = st.text_area("Describe your issue")

        submit_btn = st.form_submit_button("Submit Ticket")

        if submit_btn:
            if not (name and email and title and description):
                st.error("All fields are required.")
            else:
                resp = api_post("/tickets/", json={
                    "user_name": name,
                    "user_email": email,
                    "issue_type": issue_type,
                    "title": title,
                    "description": description
                })
                if resp.status_code == 200:
                    st.success("Ticket submitted successfully!")
                else:
                    st.error(resp.text)

# =======================================================
#                   ADMIN DASHBOARD
# =======================================================
with tab_admin:
    st.title("🛡 Admin Dashboard")

    # LOGIN
    if not st.session_state.token:
        with st.form("login_form"):
            email = st.text_input("Admin Email", value="admin@helpdesk.com")
            password = st.text_input("Password", value="admin123", type="password")
            login_btn = st.form_submit_button("Login")

            if login_btn:
                resp = api_post("/auth/token", data={
                    "username": email,
                    "password": password
                })
                if resp.status_code == 200:
                    st.session_state.token = resp.json()["access_token"]
                    st.success("Login successful!")
                    st.rerun()
                else:
                    st.error("Invalid credentials")
        st.stop()

    # LOGOUT BUTTON
    if st.button("Logout"):
        st.session_state.token = None
        st.rerun()

    st.markdown("---")
    st.subheader("🔍 Search & Filters")

    # FILTERS
    c1, c2, c3, c4 = st.columns(4)
    status_f = c1.selectbox("Status", ["All","open","in_progress","resolved","closed"])
    prio_f = c2.selectbox("Priority", ["All","urgent","high","medium","low"])
    issue_f = c3.selectbox("Issue Type", ["All","Telecom Outage","Billing Issue","Login Issue","Performance Issue","Feature Request","Other"])
    email_f = c4.text_input("Customer Email")

    params = {}
    if status_f != "All": params["status"] = status_f
    if prio_f != "All": params["priority"] = prio_f
    if issue_f != "All": params["issue_type"] = issue_f
    if email_f: params["email"] = email_f

    resp = api_get("/tickets/", params)
    tickets = resp.json() if resp.status_code == 200 else []

    now = datetime.utcnow()

    def sla_info(sla_due, status):
        if not sla_due:
            return "N/A", "sla-green"
        dt = datetime.fromisoformat(sla_due)
        diff = dt - now
        hrs = diff.total_seconds() / 3600
        if hrs >= 8: return f"{hrs:.1f}h left", "sla-green"
        if hrs >= 0: return f"{hrs:.1f}h left", "sla-yellow"
        return f"Overdue {abs(hrs):.1f}h", "sla-red"

    def priority_class(p): return f"priority-{p}"

    st.subheader("📄 Tickets")
    col1, col2 = st.columns(2)
    mid = len(tickets) // 2

    # ------------------ TICKET RENDERING ------------------
    def render_ticket(t, col):
        with col:

            sla_text, sla_class = sla_info(t["sla_due"], t["status"])
            pri_class = priority_class(t["priority"])

            st.markdown(f"""
                <div class="ticket-card">
                    <div style="display:flex; justify-content:space-between;">
                        <div>
                            <strong>#{t['id']} - {t['title']}</strong><br>
                            <small>{t['issue_type']}</small>
                        </div>
                        <div>
                            <span class="priority-badge {pri_class}">{t['priority'].upper()}</span><br>
                            <span class="sla-badge {sla_class}">{sla_text}</span>
                        </div>
                    </div>
                    <div style="margin-top:8px;">{t['description'][:200]}...</div>
                </div>
            """, unsafe_allow_html=True)

            # STATUS UPDATE
            new_status = st.selectbox(
                f"Status #{t['id']}",
                ["open","in_progress","resolved","closed"],
                index=["open","in_progress","resolved","closed"].index(t["status"]),
                key=f"status_{t['id']}"
            )

            if st.button(f"Update Status #{t['id']}", key=f"btn_status_{t['id']}"):
                res = api_patch(f"/tickets/{t['id']}/status", json={"status": new_status})
                if res.status_code == 200:
                    st.success("Status Updated")
                    st.rerun()
                else:
                    st.error(res.text)

            # NOTES
            notes_val = st.text_area(
                f"Notes #{t['id']}",
                value=t.get("notes", ""),
                key=f"notes_{t['id']}"
            )

            if st.button(f"Save Notes #{t['id']}", key=f"btn_notes_{t['id']}"):
                res = api_patch(f"/tickets/{t['id']}/notes", json={"notes": notes_val})
                if res.status_code == 200:
                    st.success("Notes Updated")
                else:
                    st.error(res.text)

            st.markdown("---")

    # RENDER TICKETS IN TWO COLUMNS
    for t in tickets[:mid]:
        render_ticket(t, col1)

    for t in tickets[mid:]:
        render_ticket(t, col2)
