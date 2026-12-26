# AI usage log

AI tools were used during development of Twiggy Genie, including substantial assistance with implementation and iteration. This log describes the assistance rather than claiming that generated code was written manually.

| Area | AI assistance | Validation or decision |
|---|---|---|
| Planning and architecture | Suggested implementation steps, module boundaries and alternatives | The project owner selected the food-ordering scope and free hosting constraint. |
| Backend and frontend | Helped generate and revise code for commerce, MCP, conversation, voice and UI | Automated unit, integration and browser checks were used to evaluate behaviour. |
| Debugging | Helped diagnose failed checks, catalogue matching and deployment issues | Changes were iterated against test output and live checks. |
| Evaluation | Helped develop test scripts, adversarial cases and reporting | Original catalogue and intent dataset were retained; six non-passing baseline cases were not counted as successes. |
| Documentation | Helped draft and edit setup, architecture and feature notes | Claims are tied to implementation and recorded test results. |

The project owner personally tested the Chrome wake-word and voice auto-submit flow and made decisions about feature priorities, hosting cost and deployment direction. This is not a claim that every other line was independently handwritten. The owner should review the code and this log before submission and add any further personally performed work that can be accurately described.

## AI inside the application

Genie uses local rules for common intents and optional Groq inference for supported descriptive requests. Model output is constrained and validated against catalogue candidates. Authorization, cart versions, dietary and spending checks, checkout approval and order persistence remain in application code, not under model control.

The walkthrough should explain these choices, what failed during testing, how changes were verified and the remaining limitations.
