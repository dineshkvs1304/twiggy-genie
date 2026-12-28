# AI usage and project contributions

I built Twiggy Genie as a solo project using AI-assisted development. I designed the overall architecture, selected the features and technology stack, and worked on the implementation and validation. I used AI as a coding and engineering assistant, including for substantial parts of the implementation, rather than claiming that every line of code was written independently.

## My contributions

- **Architecture and system design:** Designed the high-level structure of Twiggy Genie, including the separation between the storefront, Genie conversation flow, MCP interface, commerce services and persistent database. Selected the project direction, feature scope and technology choices.
- **Application development:** Wrote and modified portions of the application code, integrated suggested implementation changes, and worked through the development stages.
- **Product and interface decisions:** Designed the interface and selected the features and priorities, including voice ordering, wake-word activation and the user ordering experience.
- **Local setup and debugging:** Ran terminal commands, installed and configured dependencies, investigated errors manually and tested changes in the local environment.
- **Hands-on testing:** Tested voice input, wake-word activation, login and ordering features, and identified issues that needed correction.
- **Hosting decisions:** Selected GitHub, Render and Neon, chose free-tier hosting, and participated in the deployment and configuration process.

## How I used AI

| Area | AI assistance |
|---|---|
| Architecture support | Discussed implementation approaches, reviewed design choices and helped express the architecture in documentation. |
| Core implementation | Suggested and generated substantial code for the MCP server, commerce and ordering flows, conversation and intent handling, and frontend features. |
| Supporting implementation | Provided code examples, utility changes and step-by-step integration instructions to simplify repetitive development tasks. |
| Debugging | Helped diagnose failing tests, quantity corrections, catalogue matching, and deployment errors; proposed fixes and supplied updated code where needed. |
| Testing | Helped write and extend automated checks, interpret results, and validate the deployed application. |
| Deployment and maintenance | Assisted with hosting configuration, repository updates, automated workflows, availability checks and deployment recovery, including performing authorized operations through connected tools. |
| Documentation | Helped organise and revise project setup, architecture, evaluation and AI usage documentation. |

AI-generated code formed part of the main implementation as well as supporting work. My contribution included the architecture and product decisions, direct code and configuration changes, manual debugging, integration and hands-on testing. I do not claim an exact percentage of human-written versus AI-generated code.

## Evaluation and validation

The original evaluation dataset was retained. Its six unsuccessful cases were not counted as passes. The test results and Git history record the development iterations. The reported project tests are not the competition's hidden evaluation results.

## AI inside Genie

Genie uses local rules for common requests and optional Groq inference for supported descriptions and contextual edits. The model does not directly authorise purchases. Catalogue validation, cart versions, dietary restrictions, budgets and checkout confirmation are enforced in application code.

---

*Documentation clarified on 28 December 2026 to distinguish project ownership, personal contributions and AI assistance. This clarification does not change the submitted application's features or evaluation results.*
