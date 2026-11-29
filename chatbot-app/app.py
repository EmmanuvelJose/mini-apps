"""Chatbot UI with Streamlit + OpenAI GPT.

Run:
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."      # Windows PowerShell: $env:OPENAI_API_KEY="sk-..."
    streamlit run app.py

You can also paste the key into the sidebar instead of setting the variable.
"""
import os

import streamlit as st
from openai import OpenAI, OpenAIError

st.set_page_config(page_title="GPT Chat", page_icon="💬")

MAX_CONTEXT_MESSAGES = 20  # only send the latest messages, to control cost


# ---------- Sidebar: settings ----------
def get_default_key():
    """Look for a key in the environment, then in .streamlit/secrets.toml."""
    key = os.getenv("OPENAI_API_KEY", "")
    if not key:
        try:
            key = st.secrets.get("OPENAI_API_KEY", "")
        except Exception:  # no secrets file: that's fine
            key = ""
    return key


with st.sidebar:
    st.header("Settings")
    api_key = st.text_input("OpenAI API key", type="password", value=get_default_key())
    model = st.text_input("Model", value="gpt-4o-mini",
                          help="Any chat model your account can use.")
    system_prompt = st.text_area(
        "System prompt",
        value="You are a helpful, concise assistant.",
        help="Sets the assistant's personality and rules.",
    )
    temperature = st.slider("Temperature", 0.0, 2.0, 0.7, 0.1,
                            help="Lower = focused, higher = more creative.")
    if st.button("Clear chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# ---------- Chat history lives in session_state ----------
# Streamlit re-runs this whole script on every interaction, so anything that
# must survive between runs has to be stored in st.session_state.
if "messages" not in st.session_state:
    st.session_state.messages = []

st.title("💬 GPT Chat")

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

if not st.session_state.messages:
    st.caption("Ask me anything to get started.")


# ---------- Talking to the model ----------
def stream_reply(client):
    """Yield the reply piece by piece so the UI can show it as it's written."""
    history = st.session_state.messages[-MAX_CONTEXT_MESSAGES:]
    messages = [{"role": "system", "content": system_prompt}] + history
    stream = client.chat.completions.create(
        model=model, messages=messages, temperature=temperature, stream=True
    )
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


if prompt := st.chat_input("Type your message"):
    if not api_key:
        st.info("Add your OpenAI API key in the sidebar to continue.")
        st.stop()

    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        try:
            client = OpenAI(api_key=api_key)
            reply = st.write_stream(stream_reply(client))
            st.session_state.messages.append({"role": "assistant", "content": reply})
        except OpenAIError as err:
            # Drop the unanswered question so the history stays consistent.
            st.session_state.messages.pop()
            st.error(f"OpenAI error: {err}")
