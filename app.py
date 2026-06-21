import streamlit as st

import legal_search_core as core
import openai_answer


VALIDATION_QUESTIONS = [
    "Who approves building construction in municipal/JDA area?",
    "What happens if construction starts without permission?",
    "What is the RERA rule on taking advance before agreement?",
    "Who hears revenue appeals?",
    "Who can alter municipal boundaries?",
    "What is the process for land acquisition compensation?",
    "What stamp duty category applies to conveyance/lease/power of attorney?",
    "What is the occupancy certificate process?",
    "What is the appeal path against a municipal order?",
    "Which law overrides in case of conflict?",
]


st.set_page_config(page_title="Rajasthan Law Master Search", page_icon="LM", layout="wide")

st.title("Rajasthan Law Master Search")
st.caption("Act -> section/rule/article -> cited text -> authority -> procedure -> risk/appeal -> confidence")

try:
    options = core.get_filter_options()
except core.SearchError as exc:
    st.error(str(exc))
    st.stop()

query_from_example = st.session_state.pop("query_from_example", "")

with st.sidebar:
    st.header("Filters")
    top = st.slider("Results", min_value=3, max_value=25, value=10)
    act = st.selectbox("Act", ["All"] + options["acts"])
    classification = st.selectbox("Classification", ["All"] + options["classifications"])
    section = st.text_input("Section / rule / article")
    st.divider()
    st.header("Answer Mode")
    use_ai_answer = st.toggle(
        "Friendly OpenAI answer",
        value=openai_answer.api_key_available(),
        help="Uses only retrieved chunks and citations. Requires OPENAI_API_KEY.",
    )
    model = st.text_input("OpenAI model", value=openai_answer.model_name())
    st.divider()
    st.header("Validation")
    for question in VALIDATION_QUESTIONS:
        if st.button(question, use_container_width=True):
            st.session_state["query_from_example"] = question
            st.rerun()

query = st.text_input("Question", value=query_from_example, placeholder="Who can approve building permission?")
search_clicked = st.button("Search", type="primary")

if search_clicked or query.strip():
    try:
        rows = core.search(
            core.DEFAULT_DB,
            query,
            top=top,
            act=None if act == "All" else act,
            classification=None if classification == "All" else classification,
            section=section.strip() or None,
        )
    except (core.SearchError, ValueError) as exc:
        st.error(str(exc))
        st.stop()

    answer = core.build_reference_answer(query, rows)
    st.subheader("Direct Answer")
    st.write(answer["direct_answer"])
    st.metric("Confidence", answer["confidence"], help=answer["confidence_reason"])

    friendly_tab, answer_tab, results_tab, prompt_tab = st.tabs(
        ["Friendly Answer", "Cited Answer", "Retrieved Sections", "Prompt"]
    )

    with friendly_tab:
        if not use_ai_answer:
            st.info("Turn on Friendly OpenAI answer to generate a more digestible explanation from the retrieved chunks.")
            st.code("export OPENAI_API_KEY='your_api_key_here'\npython -m streamlit run app.py", language="bash")
        elif not openai_answer.api_key_available():
            st.warning("OPENAI_API_KEY is not set. Add it to your environment, then restart Streamlit.")
            st.code("export OPENAI_API_KEY='your_api_key_here'\npython -m streamlit run app.py", language="bash")
        elif not rows:
            st.info("No retrieved chunks to summarize.")
        else:
            with st.spinner("Writing a digestible cited answer..."):
                try:
                    friendly_answer = openai_answer.generate_digestible_answer(query, rows, model=model.strip())
                except openai_answer.OpenAIAnswerError as exc:
                    st.error(str(exc))
                else:
                    st.markdown(friendly_answer)

    with answer_tab:
        sections = [
            ("Legal basis", "legal_basis", "quote"),
            ("Who has power / who must act", "who_has_power", "text"),
            ("Procedure", "procedure", "text"),
            ("Documents", "documents", "text"),
            ("Appeal / forum", "appeal_forum", "text"),
            ("Penalty / risk", "penalty_risk", "text"),
        ]
        for title, key, text_key in sections:
            st.markdown(f"### {title}")
            items = answer[key]
            if not items:
                st.info("Not found in retrieved chunks.")
                continue
            for item in items:
                st.markdown(f"**{item['citation']}**")
                st.write(item[text_key])

    with results_tab:
        if not rows:
            st.info("No matches found.")
        for index, row in enumerate(rows, 1):
            label_parts = [row["act_name"]]
            if row["section"]:
                label_parts.append(f"Section {row['section']}")
            if row["heading"]:
                label_parts.append(row["heading"])
            with st.expander(f"{index}. {' | '.join(label_parts)}", expanded=index <= 3):
                st.write(f"Source file: {row['source_file']}")
                st.write(f"Chapter: {row['chapter'] or 'Not specified'}")
                st.write(f"Classification: {row['classification'] or 'Not classified'}")
                st.write(f"Chunk ID: {row['chunk_id']}")
                st.write(core.compact_text(row["text"], 1600))

    with prompt_tab:
        try:
            prompt = core.DEFAULT_DB.with_name("rag_answer_prompt.txt").read_text(encoding="utf-8")
        except OSError:
            prompt = "Prompt file not found."
        st.code(prompt, language="markdown")
else:
    st.info("Enter a question or choose a validation query.")
