# Extraction Evaluation Harness

Run from `apps/api`:

```bash
# Deterministic mock validation (CI-safe)
uv run python -m evaluation.run --provider mock

# Live OpenAI evaluation (explicit credentials and cost)
OPENAI_API_KEY=... OPENAI_MODEL=... \
uv run python -m evaluation.run --provider openai
```

Fixtures live in `fixtures/1.0/cases.json`. Regenerate with:

```bash
uv run python -m evaluation.generate_fixtures
```

Mock results are harness validation only, not model accuracy claims. See
`docs/testing/AI_EVALUATION.md` for metric definitions, cost caveats and limitations.
