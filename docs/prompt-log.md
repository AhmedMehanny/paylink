# Prompt Log

| Date | Author | Stage | Tool and model | Prompt | Summary of answer | Verdict |
|---|---|---|---|---|---|---|
| 2026-11-21 | Mayada | Setup | ChatGPT - GPT-6 | Help me set up a minimal FastAPI application for PayLink. | Provided a basic FastAPI app with a root endpoint. | Accepted - App ran successfully and returned HTTP 200. |
| 2026-11-21 | Mayada | Dependencies | ChatGPT - GPT-6 | Help me organize Python dependencies into runtime and development files. | Suggested separate requirements files. | Accepted - Both files were created successfully. |
| 2026-11-21 | Mayada | Testing | ChatGPT - GPT-6 | The pytest command cannot find the src module. How can I fix it? | The initial command was unsuccessful; suggested using python -m pytest. | Fixed - The revised command ran successfully. |
| 2026-11-21 | Mayada | Docker Compose | ChatGPT - GPT-6 | My Docker Compose configuration has YAML errors. Help me correct it. | Reviewed the configuration and provided a corrected complete version. | Fixed - The corrected configuration validated successfully. |
| 2026-11-21 | Mayada | Linting | ChatGPT - GPT-6 | Ruff reports an import sorting issue. How can I fix it? | Suggested running ruff check . --fix. | Accepted - All Ruff checks passed afterward. |
| 2026-11-21 | Mayada | CI/CD | ChatGPT - GPT-6 | Help me configure GitHub Actions to run linting, tests, and Docker build. | Provided a workflow for push and pull request events. | Accepted - Both workflows passed successfully. |
| 2026-11-23 | Hoda | Design | ChatGPT - GPT-6 | Generate code for the Use Case Diagrams, Domain Class Diagrams, and ER Diagrams based on the PayLink requirements, for use in Mermaid Live Editor. | Explained that Mermaid does not natively support Use Case Diagrams, so PlantUML was used for those diagrams, while Mermaid was retained for the Domain Class and ER Diagrams. | Accepted – The generated codes were well-structured and covered the required details. |