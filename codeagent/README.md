# Codeagent Crew

Welcome to the Codeagent Crew project, powered by [crewAI](https://crewai.com). This template is designed to help you set up a multi-agent AI system with ease, leveraging the powerful and flexible framework provided by crewAI. Our goal is to enable your agents to collaborate effectively on complex tasks, maximizing their collective intelligence and capabilities.

## Installation

Ensure you have Python >=3.10 <3.14 installed on your system. This project uses [UV](https://docs.astral.sh/uv/) for dependency management and package handling, offering a seamless setup and execution experience.

First, if you haven't already, install uv:

```bash
pip install uv
```

Next, navigate to your project directory and install the dependencies:

(Optional) Lock the dependencies and install them by using the CLI command:
```bash
crewai install
```
### Customizing

**Add your `OPENAI_API_KEY` into the `.env` file**

- Modify `src/codeagent/config/agents.yaml` to define your agents
- Modify `src/codeagent/config/tasks.yaml` to define your tasks
- Modify `src/codeagent/crew.py` to add your own logic, tools and specific args
- Modify `src/codeagent/main.py` to add custom inputs for your agents and tasks

## Running the Project

To kickstart your crew of AI agents and begin task execution, run this from the root folder of your project:

```bash
$ crewai run
```

This command initializes the codeagent Crew, assembling the agents and assigning them tasks as defined in your configuration.

This example, unmodified, will run the create a `report.md` file with the output of a research on LLMs in the root folder.

## Understanding Your Crew

The codeagent Crew is composed of multiple AI agents, each with unique roles, goals, and tools. These agents collaborate on a series of tasks, defined in `config/tasks.yaml`, leveraging their collective skills to achieve complex objectives. The `config/agents.yaml` file outlines the capabilities and configurations of each agent in your crew.

### Agent flow

```mermaid
flowchart TD
    User([User request]) --> Guardrail{Guardrail agent}

    Guardrail -->|"greeting / harmful /\nprompt injection / chitchat /\noff-topic"| Reply[Reply directly,\nno crew invoked]
    Reply --> Guardrail

    Guardrail -->|"allowed: code or\nsecurity related"| Lead[Engineering lead\ndesigns the system]

    Lead --> FSE[Full-stack engineer\nwrites frontend + backend code]

    FSE --> TE[Test engineer\nwrites & runs pytest suite]

    TE -->|tests fail| Fix1[Fix the code]
    Fix1 --> TE
    TE -->|all tests pass| SE[Security engineer\npenetration tests + bandit scan]

    SE -->|vulnerability found| Fix2[Fix the underlying code]
    Fix2 --> SE
    SE -->|clean scan, tests pass| Done([Secure application\ndelivered in sandbox/])
```

1. **Guardrail agent** screens every incoming request. Anything that isn't a legitimate software-build request or a code/security question (greetings, chitchat, off-topic asks, harmful requests, or prompt-injection attempts) is answered directly and never reaches the crew — the guardrail just waits for the next request, so this step is a standing cycle in front of everything else.
2. Requests that pass the guardrail are handed to the **engineering lead**, who produces a design and assigns work.
3. The design goes to the **full-stack engineer**, who writes the frontend and backend code into the shared sandbox.
4. The code goes to the **test engineer**, who writes and runs the pytest suite. If any test fails, the test engineer fixes the code itself and re-runs the suite, looping until everything passes.
5. Once tests pass, the **security engineer** runs penetration tests and a bandit scan. If a vulnerability is found, the security engineer fixes the underlying code directly and re-scans/re-tests until the scan is clean — the fix does not get routed back to the full-stack engineer, since the security engineer has the same sandbox tools and is responsible for closing the loop itself.

## Support

For support, questions, or feedback regarding the Codeagent Crew or crewAI.
- Visit our [documentation](https://docs.crewai.com)
- Reach out to us through our [GitHub repository](https://github.com/joaomdmoura/crewai)
- [Join our Discord](https://discord.com/invite/X4JWnZnxPb)
- [Chat with our docs](https://chatg.pt/DWjSBZn)

Let's create wonders together with the power and simplicity of crewAI.
