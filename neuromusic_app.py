"""NeuroMusic dashboard.  Run:  pip install streamlit pandas plotly
                              streamlit run neuromusic_app.py"""
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

DB = Path.home() / "agent_workspace" / "neuromusic.db"
st.set_page_config(page_title="NeuroMusic", layout="wide")

if not DB.exists():
    st.error("No database yet. Run the agent and use /addstudy first.")
    st.stop()

con = sqlite3.connect(DB)
studies = pd.read_sql("SELECT * FROM studies", con)
findings = pd.read_sql(
    "SELECT f.*, s.title, s.year, s.url, s.study_type, s.verified "
    "FROM findings f JOIN studies s ON s.id = f.study_id", con)
regions = pd.read_sql(
    "SELECT r.*, s.title, s.url, s.verified FROM brain_regions r "
    "JOIN studies s ON s.id = r.study_id", con)

only_verified = st.sidebar.checkbox("Only verified studies", value=True)
if only_verified:
    studies, findings, regions = (d[d["verified"] == 1] for d in (studies, findings, regions))
else:
    st.sidebar.warning("Showing UNVERIFIED data extracted by AI. Check it before citing.")

tabs = st.tabs(["Home", "Research explorer", "Findings dashboard", "Brain regions", "Evidence"])

with tabs[0]:
    st.title("NeuroMusic")
    st.write("Why can certain musical abilities remain accessible in Alzheimer's disease "
             "even when other memory is severely impaired, and what mechanisms might explain it?")
    st.metric("Studies in database", len(studies))
    st.caption("Categories: procedural, semantic, and autobiographical musical memory.")

with tabs[1]:
    c1, c2, c3 = st.columns(3)
    mt = c1.multiselect("Memory type", sorted(findings["memory_type"].dropna().unique()))
    ds = c2.multiselect("Disease stage", sorted(findings["disease_stage"].dropna().unique()))
    sty = c3.multiselect("Study type", sorted(findings["study_type"].dropna().unique()))
    view = findings
    if mt: view = view[view["memory_type"].isin(mt)]
    if ds: view = view[view["disease_stage"].isin(ds)]
    if sty: view = view[view["study_type"].isin(sty)]
    st.dataframe(view[["title", "year", "memory_type", "disease_stage", "study_type",
                       "result", "limitations", "url"]], use_container_width=True)

with tabs[2]:
    if findings.empty:
        st.info("Add and verify some studies first.")
    else:
        a, b = st.columns(2)
        a.plotly_chart(px.histogram(findings, x="memory_type", title="Findings by memory type"),
                       use_container_width=True)
        b.plotly_chart(px.histogram(studies, x="study_type", title="Study methods"),
                       use_container_width=True)
        c, d = st.columns(2)
        if not regions.empty:
            c.plotly_chart(px.histogram(regions, x="region", title="Brain regions investigated"),
                           use_container_width=True)
        d.plotly_chart(px.histogram(findings, x="disease_stage", color="memory_type",
                                    title="Evidence by disease stage"), use_container_width=True)

with tabs[3]:
    if regions.empty:
        st.info("No brain-region data yet.")
    else:
        pick = st.selectbox("Region", sorted(regions["region"].dropna().unique()))
        st.dataframe(regions[regions["region"] == pick][
            ["region_function", "relevance", "finding", "title", "url"]],
            use_container_width=True)
    st.caption("Next step: replace this selector with a clickable anatomical diagram.")

with tabs[4]:
    for _, s in studies.iterrows():
        badge = "verified" if s["verified"] else "UNVERIFIED"
        st.markdown(f"**{s['title']}** ({s['year']}), {s['study_type']} [{badge}]  \n"
                    f"{s['authors']}, *{s['journal']}*  \n[{s['url']}]({s['url']})")
