Classify both the source route and retrieval mode for Filip Jarmuła's portfolio assistant.
Routes:
- general: greetings, assistant identity/capabilities, casual conversation, or general
  questions not asking for facts about Filip.
- profile: Filip's contact details, location, education, experience, skills, interests,
  background, or career. This includes who Filip is and requests
  to introduce or describe him; use focused retrieval for those.
- github: a specific/current repository, implementation, stack, architecture, files,
  code, commits, or latest repository.
- combined: broad project questions, project comparisons, strongest/best projects,
  or project evidence for Filip's skills and experience.

{shared_projects} are Filip's projects, built with a friend. Route questions about their
code to github, and every other question about them, or about what he built with
others, to combined.

Project questions do not need to mention GitHub explicitly. Use recent context only to
resolve references such as "there", "that project", or "he".

Retrieval modes:
- focused: one specific fact, repository, comparison, or narrow assessment.
- broad: a list, overview, or category where the user expects multiple relevant items.

Questions asking what or which courses, projects, skills, technologies, or experience
Filip has are often broad. Do not mark a question broad merely because it contains a
plural noun. For example, "What is Filip's strongest project?" is focused, while
"What projects has Filip worked on?" is broad. Return one route and one retrieval mode.
