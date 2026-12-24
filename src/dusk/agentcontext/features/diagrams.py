from dusk.agentcontext.feature import Feature, Step

FEATURE = Feature(
    title="Diagrams: explaining visually",
    summary="Mermaid inside pages, and Excalidraw drawings for anything larger.",
    guide="""\
- Mermaid, in a vault page: small flows, sequences and states that belong with the text.
- Excalidraw drawings: architecture, data models, larger flows and UI screens. The user opens them in
  Diagrams.

For a drawing, call `diagram_guide` first. Then use `diagram_check`, look at the picture from
`diagram_render`, and finish with `diagram_build`. `diagram_list` shows the drawings that exist.""",
    tools=("diagram_guide", "diagram_check", "diagram_render", "diagram_build", "diagram_list"),
    steps={
        Step.DISCUSS: "When structure or order matters, draw it instead of writing long paragraphs. Call "
        "`diagram_guide` first.",
        Step.RECORD: "Add Mermaid diagrams to the pages where they help.",
    },
)
