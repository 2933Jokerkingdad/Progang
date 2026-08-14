import streamlit as st
from datetime import datetime

# Page configuration
st.set_page_config(
    page_title="DriveAlert - Driver Drowsiness Detection",
    page_icon="👁️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom styling
st.markdown("""
    <style>
    body {
        background-color: #000000;
        color: #00ffff;
    }
    .stApp {
        background-color: #000000;
    }
    .main {
        background-color: #000000;
    }
    .main-header {
        font-size: 3em;
        color: #a020f0;
        font-weight: bold;
        text-align: center;
        margin-bottom: 1em;
    }
    .hero-section {
        background: linear-gradient(135deg, #a020f0 0%, #00ffff 100%);
        padding: 3em;
        border-radius: 1em;
        color: #000000;
        text-align: center;
        margin-bottom: 2em;
    }
    .feature-box {
        background: #1a1a1a;
        padding: 1.5em;
        border-radius: 0.8em;
        margin: 1em 0;
        border-left: 4px solid #a020f0;
        color: #00ffff;
    }
    h1, h2, h3 {
        color: #a020f0;
    }
    p {
        color: #00ffff;
    }
    </style>
""", unsafe_allow_html=True)

# Sidebar navigation
with st.sidebar:
    st.image("https://img.icons8.com/color/96/000000/driver.png", width=80)
    st.title("DriveAlert")
    st.write("Keeping drivers safe with AI-powered drowsiness detection")
    st.divider()
    page_info = st.selectbox(
        "Select a section:",
        ["🏠 Home", "📊 Scoring System", "📷 Camera Detection"],
        index=0
    )

# Main content
st.markdown('<div class="hero-section">', unsafe_allow_html=True)
st.markdown("""
# 👁️ DriveAlert
## AI-Powered Driver Drowsiness Detection System
*Ensuring safer roads, one detection at a time*
""")
st.markdown('</div>', unsafe_allow_html=True)

# Overview section
col1, col2, col3 = st.columns(3)

with col1:
    st.markdown("""
    <div class="feature-box">
    <h3>🎯 Real-Time Detection</h3>
    <p>Detect drowsiness patterns instantly using advanced computer vision</p>
    </div>
    """, unsafe_allow_html=True)

with col2:
    st.markdown("""
    <div class="feature-box">
    <h3>📈 Smart Scoring</h3>
    <p>Get detailed drowsiness scores and risk assessments</p>
    </div>
    """, unsafe_allow_html=True)

with col3:
    st.markdown("""
    <div class="feature-box">
    <h3>⚠️ Safety Alerts</h3>
    <p>Receive immediate notifications when drowsiness is detected</p>
    </div>
    """, unsafe_allow_html=True)

# Key statistics
st.subheader("Why DriveAlert?")

stat_col1, stat_col2, stat_col3, stat_col4 = st.columns(4)
with stat_col1:
    st.metric("Detection Accuracy", "94.2%", "+2.1%")
with stat_col2:
    st.metric("Response Time", "180ms", "-50ms")
with stat_col3:
    st.metric("Active Users", "1,240", "+120")
with stat_col4:
    st.metric("Incidents Prevented", "342", "+28")

# Features overview
st.divider()
st.subheader("🚀 Key Features")

features = [
    {
        "title": "Real-Time Camera Monitoring",
        "description": "Uses your device's camera to continuously monitor driver facial features and detect signs of drowsiness including eye closure duration, blink rate, and head position."
    },
    {
        "title": "Advanced Scoring System",
        "description": "Proprietary algorithm analyzes multiple drowsiness indicators and provides a comprehensive drowsiness score (0-100) with detailed breakdown of risk factors."
    },
    {
        "title": "Smart Alerts & Notifications",
        "description": "Customizable alert system that can trigger audio warnings, visual notifications, or send alerts to emergency contacts when critical drowsiness levels are detected."
    },
    {
        "title": "Driving Analytics",
        "description": "Track your driving patterns over time with detailed analytics showing peak drowsiness times, road conditions correlation, and personalized safety recommendations."
    }
]

for i, feature in enumerate(features, 1):
    st.markdown(f"""
    <div class="feature-box">
    <h4>{i}. {feature['title']}</h4>
    <p>{feature['description']}</p>
    </div>
    """, unsafe_allow_html=True)

# Call to action
st.divider()
col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    st.info("""
    ### 🔧 Getting Started
    Use the navigation menu to:
    1. **View the Scoring System** - Learn about our drowsiness assessment methodology
    2. **Try Camera Detection** - Test the real-time detection with your camera
    """)

# Footer
st.divider()
st.markdown("""
<div style="text-align: center; color: #666; margin-top: 3em;">
    <p><strong>DriveAlert v1.0</strong> | Built with Streamlit & OpenCV</p>
    <p>Last updated: """ + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + """</p>
    <p>For safety concerns, please consult with professional driving authorities</p>
</div>
""", unsafe_allow_html=True)
