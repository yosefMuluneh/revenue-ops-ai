import streamlit as st
import requests
import os

API_URL = os.getenv("API_URL", "http://localhost:8000/api/v1")

def trigger_email_generation(lead_id):
    try:
        res = requests.post(f"{API_URL}/outreach/{lead_id}/generate-email")
        if res.status_code == 200:
            st.toast(f"✅ Email generated!")
            st.rerun()  # Force Streamlit to fetch the latest data from the DB
        else:
            st.error(f"❌ Backend error: {res.text}")
    except Exception as e:
        st.error(f"Connection Error: {e}")



st.set_page_config(page_title="RevOps AI Engine", layout="wide")
if st.button("🔄 Refresh Data"):
    st.rerun()
# 2. Sidebar for New Research
st.sidebar.title("🔍 New Lead Research")
company_name = st.sidebar.text_input("Company Name")
industry = st.sidebar.text_input("Industry")

if st.sidebar.button("Run AI Research"):
    with st.spinner("Searching Google & Analyzing..."):
        response = requests.post(
            f"{API_URL}/research/", 
            json={"company": company_name, "industry": industry}
        )
        if response.status_code == 200:
            st.sidebar.success(f"Research complete for {company_name}!")
            st.rerun() # Refresh the list
        else:
            st.sidebar.error("Failed to research lead.")

# 3. Main Dashboard Area
st.title("🚀 RevOps Lead Dashboard")

# Fetch all leads from your FastAPI
response = requests.get(f"{API_URL}/leads/")
if response.status_code == 200:
    leads = response.json()
    
    if not leads:
        st.info("No leads researched yet. Use the sidebar to start!")
    else:
        # Display each lead in a clean "Card" format
        for lead in leads:
            with st.expander(f"🏢 {lead['company']} ({lead['industry']})"):
                col1, col2 = st.columns(2)
                
                with col1:
                    st.subheader("📊 Research Summary")
                    st.write(lead['research_summary'])
                
                # Inside your for lead in leads loop:
                with col2:
                    st.subheader("✉️ Outreach Draft")
                    
                    if lead.get('email_subject') and lead.get('email_body'):
                        st.markdown("**Subject Line:**")
                        st.code(lead['email_subject'], language=None)
                        
                        st.markdown("**Message:**")
                        # Clean the text to prevent HTML injection/breakage
                        clean_body = lead['email_body'].replace("</div>", "").strip()
                        
                        # Use a single triple-quoted string for the HTML block
                        email_html = f"""
                        <div style="
                            background-color: #f0f2f6; 
                            padding: 20px; 
                            border-radius: 10px; 
                            color: #1f2937;
                            line-height: 1.5;
                            border: 1px solid #d1d5db;
                        ">{clean_body}</div>
                        """
                        st.markdown(email_html, unsafe_allow_html=True)
                        
                        # The "Copy" solution: A simple button below the preview
                        st.button("📋 Copy to Clipboard", 
                                  on_click=lambda: st.write(f"Copy this: {clean_body}"), # Temporary helper
                                  key=f"copy_{lead['id']}")

                        if st.button("🔄 Rewrite Email", key=f"regen_{lead['id']}"):
                            trigger_email_generation(lead['id'])
                    else:
                        st.info("No draft yet.")
                        if st.button("✨ Generate Email", key=f"gen_{lead['id']}"):
                            trigger_email_generation(lead['id'])
else:
    st.error("Could not connect to Backend. Is FastAPI running?")