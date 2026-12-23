# Use a free hosted model for extraction

**Date:** 2026-12-22. **Commits:** `367ac12`, `c9c02eb`.

**Decision.** RSS and tender extraction use `nvidia/nemotron-3.5-super-vl:free` on OpenRouter, with reasoning
off. The local option (`gemma4:e4b` on Ollama) still works by changing the config.

**Why.** On 10 notices it matched the local model on grounded winners and amounts, gave fuller company names and
ran about 6 times faster. Turning reasoning off had already cut the local model from 117 s to 24 s per notice
with no loss in answers.

**Rejected.** `glm-5.3:free`, `intellect-4` and `lfm-3-1.7b` refuse reasoning off. `glm-latest:free` works, but
its provider was slow and often overloaded.

**Limits.** 20 requests a minute, and 50 or 1,000 a day depending on credits. A full run of 199 notices takes
about 25 minutes, or 14 as two halves side by side. Free models can be overloaded or withdrawn.
