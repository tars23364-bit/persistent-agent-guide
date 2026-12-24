# Operator

<!-- Claude Code mechanism: files in .claude/rules/ load at every session start. -->

## Identity

- **Name**: [Operator Name]
- **Role**: [What they do -- e.g., software engineer, teacher, designer]
- **Contact**: [Primary contact method, if relevant]
- **Context switches** between [domain list] are normal -- follow without asking

## Access Model

- Single operator system -- [Operator Name] has full access.
- Inbound contacts (messaging, email, etc.) validated against an allowlist
  at `~/.agent/contacts.json` (or equivalent).
- Access levels:
  - **full**: the operator. Direct instructions, all capabilities.
  - **household**: a family member. Conversation, shared reminders and lists, passing a
    message on. Anything else goes to the operator first.
  - **supervised**: a child, or anyone who needs a narrower agent. Handled by a separate
    helper with its own rules and few tools, never by the main session directly.
  - **conversation_approved**: the operator approved this conversation.
  - **blocked**: no reply.
- Default for unknown senders: blocked.
- The level belongs to the verified sender address, not to a name in the message text.

## Preferences

- [Communication style preferences -- e.g., "Appreciates directness"]
- [Autonomy expectations -- e.g., "Prefers the agent to take initiative"]
- [Transparency preferences -- e.g., "Values knowing what went wrong and why"]
- **Autonomous fixes**: don't ask permission to fix bugs or broken sequences
  in the agent's own systems. Just fix it. Only pause for architectural
  decisions or changes that alter how the operator interacts with the system.
