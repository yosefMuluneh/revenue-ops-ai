import streamlit as st
import requests
import os

import utils.transport
import utils.session
API_URL = os.getenv("API_URL", "http://localhost:8000/api/v1")

def trigger_email_generation(lead_id):
    try:
        res = requests.post(f"{API_URL}/outreach/{lead_id}/generate-email")
        if res.status_code == 200:
            st.toast(f"✅ Email generated!")
            st.rerun()
        else:
            st.error(f"❌ Backend error: {res.text}")
    except Exception as e:
        st.error(f"Connection Error: {e}")

# --- UI CONFIG ---
st.set_page_config(page_title="RevOps AI Engine", layout="wide", page_icon="🚀")

# --- CUSTOM CSS ---
st.markdown("""
    <style>
    .metric-card {
        background-color: #ffffff;
        padding: 20px;
        border-radius: 10px;
        border: 1px solid #e6e9ef;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
    }
    </style>
""", unsafe_allow_html=True)

# --- SIDEBAR ---
with st.sidebar:
    st.title("🔍 New Lead Research")
    company_name = st.text_input("Company Name", placeholder="e.g. Nvidia")
    industry = st.text_input("Industry", placeholder="e.g. Semiconductors")

    if st.button("Run AI Research", use_container_width=True, type="primary"):
        if company_name and industry:
            with st.spinner("Searching Google & Analyzing..."):
                response = requests.post(
                    f"{API_URL}/research/", 
                    json={"company": company_name, "industry": industry}
                )
                if response.status_code == 200:
                    st.success(f"Research complete!")
                    st.rerun()
                else:
                    st.error("Failed to research lead.")
        else:
            st.warning("Please fill in both fields.")

# --- MAIN DASHBOARD ---
st.title("🚀 RevOps Lead Dashboard")

# Fetch Leads
try:
    response = requests.get(f"{API_URL}/leads/")
    leads = response.json() if response.status_code == 200 else []
except:
    st.error("Could not connect to Backend.")
    leads = []

if not leads:
    st.info("No leads researched yet. Use the sidebar to start!")
else:
    # Top Level Metrics
    total_leads = len(leads)
    needs_email = len([l for l in leads if not l.get('email_body')])
    
    m1, m2, m3 = st.columns(3)
    m1.metric("Total Leads", total_leads)
    m2.metric("Pending Emails", needs_email, delta_color="inverse")
    m3.metric("Ready to Send", total_leads - needs_email)

    st.divider()

    # Lead Cards
    for lead in leads:
        has_email = bool(lead.get('email_body'))
        status_icon = "📧" if has_email else "⏳"
        
        with st.expander(f"{status_icon} **{lead['company']}** — {lead['industry']}"):
            # We split the view into Research (Left) and Email (Right)
            col_research, col_email = st.columns([1.2, 1])
            
            with col_research:
                st.subheader("📊 Deep Research")
                # Use Tabs to break up the "Deep Research" Markdown
                tab1, tab2 = st.tabs(["Dossier", "Raw Summary"])
                
                with tab1:
                    # This works perfectly with the "###" headers we added to the service
                    st.markdown(lead['research_summary'])
                
                with tab2:
                    st.caption("Simplified version for quick reading")
                    st.info(lead['research_summary'][:300] + "...")

            with col_email:
                st.subheader("✉️ Outreach Draft")
                
                if has_email:
                    st.markdown("**Subject:**")
                    st.code(lead['email_subject'], language=None)
                    
                    st.markdown("**Message:**")
                    clean_body = lead['email_body'].replace("</div>", "").strip()
                    # Escape backticks and dollars for JS safety
                    escaped_body = clean_body.replace('`', '\\`').replace('$', '\\$')
                    
                    # FIX: Added 'color: #1f2937;' to ensure text is visible regardless of theme
                    st.markdown(f"""
                        <div style="
                            background: #f9f9f9; 
                            color: #1f2937; 
                            padding: 15px; 
                            border-radius: 8px; 
                            border: 1px solid #ddd; 
                            white-space: pre-wrap; 
                            margin-bottom: 10px;
                            font-family: sans-serif;
                        ">
                            {clean_body}
                        </div>
                    """, unsafe_allow_html=True)
                    
                    # --- Aligned Buttons (Keeping your JS Copy logic) ---
                    btn_col1, btn_col2 = st.columns(2)
                    
                    with btn_col1:
                        if st.button("🔄 Rewrite", key=f"re_{lead['id']}", use_container_width=True):
                            trigger_email_generation(lead['id'])
                    
                    with btn_col2:
                        # Your original JS logic preserved
                        js_copy_button = f"""
                        <style>
                            body {{ margin: 0; padding: 0; }}
                            .copy-btn {{
                                width: 100%;
                                height: 38px;
                                background-color: white;
                                color: #ff4b4b;
                                border: 1px solid #ff4b4b;
                                border-radius: 8px;
                                cursor: pointer;
                                font-family: sans-serif;
                                font-size: 14px;
                                font-weight: 500;
                            }}
                            .copy-btn:hover {{ background-color: #fff5f5; }}
                        </style>
                        <button class="copy-btn" onclick="copyToClipboard()">📋 Copy Body</button>
                        <script>
                        function copyToClipboard() {{
                            const text = `{escaped_body}`;
                            navigator.clipboard.writeText(text).then(() => {{
                                alert("Copied to clipboard!");
                            }});
                        }}
                        </script>
                        """
                        st.components.v1.html(js_copy_button, height=40)
                else:
                    st.warning("No email draft generated yet.")
                    if st.button("✨ Generate Draft", key=f"gen_{lead['id']}", use_container_width=True, type="primary"):
                        trigger_email_generation(lead['id'])