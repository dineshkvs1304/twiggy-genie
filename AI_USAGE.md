# AI usage log

I used AI assistance throughout the project, mainly for planning, code implementation, debugging, test development and documentation.

| Work | How AI helped |
|---|---|
| Implementation | Suggested and generated code for the MCP server, ordering flow, conversation handling and frontend. |
| Debugging | Helped investigate failed tests, quantity corrections, catalogue matching and deployment errors. |
| Testing | Helped write and extend automated checks and interpret their results. |
| Documentation | Helped organise and edit the setup and architecture notes. |

My own decisions included the project scope, feature priorities, free hosting requirement and deployment direction. I personally tested the Chrome wake-word and automatic voice submission flow, along with account navigation and conversational behaviour.

The original evaluation dataset was retained. Its six unsuccessful cases were not counted as passes. The test results and Git history record the development iterations.

## AI in Genie

Genie uses local rules for common requests and optional Groq inference for supported descriptions and contextual edits. The model does not directly authorise purchases. Catalogue validation, cart versions, dietary restrictions, budgets and checkout confirmation are enforced in application code.
