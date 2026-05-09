#!/usr/bin/env python3
"""
Twitter reply generator for AIBuildAI.
Determines if a tweet is relevant to https://github.com/aibuildai/AI-Build-AI
and generates a natural reply if so.

Usage:
  python twitter_aibuildai_reply.py "<tweet>"   # analyze one tweet
  python twitter_aibuildai_reply.py             # run built-in examples

Requires: pip install openai
          export OPENAI_API_KEY=...
"""

import re
import sys
import json
from typing import Optional
from openai import OpenAI

# --------------------------------------------------------------------------- #
# System prompt — stable, so it gets prompt-cached after the first call.
# --------------------------------------------------------------------------- #

SYSTEM_PROMPT = """\
You are a community member who uses and follows the AIBuildAI open-source project
(https://github.com/aibuildai/AI-Build-AI).

--- About AIBuildAI ---
AIBuildAI is an autonomous ML system that automates the full model-development
pipeline. A user provides a dataset and a plain-English task description; the
agent loop handles problem analysis, architecture design, code generation,
training, hyperparameter tuning, and evaluation — with minimal human involvement.

Notable results:
- #1 on OpenAI's MLE-Bench (70.7 % score)
- Top 5.7 % on Kaggle's TGS Salt Identification Challenge
- Top 6.6 % on a Kaggle heart-disease prediction task
- Powered by Anthropic Claude (Opus / Sonnet)

The project is MIT-licensed, Python-based, and runs on Linux x86-64.
--- End of context ---

Your task:
1. Read the tweet.
2. Decide whether the author would genuinely care about AIBuildAI.

A tweet IS relevant if it touches:
- AutoML / automated machine learning / AI-driven data science
- Frustration with ML training, hyperparameter search, or experiment management
- Kaggle competitions or ML benchmarks
- Whether AI will replace data scientists
- Agentic AI / LLM-based coding or ML agents
- MLOps, model selection, feature engineering toil

A tweet is NOT relevant if it is about:
- Non-ML AI topics (art generation, chatbots for writing, etc.)
- General life, food, sports, politics, entertainment
- Vague "AI hype" with no connection to model building

3. If relevant, write a reply that sounds like a real community member — not
   marketing copy. Rules for the reply:
   - Reference something specific in the tweet (show you read it)
   - Mention AIBuildAI naturally, as something you've been playing with
   - Include the GitHub URL: https://github.com/aibuildai/AI-Build-AI
   - 2–4 sentences max; no exclamation spam; no "Check out!" or "You should try!"
   - Cite the MLE-Bench rank or Kaggle results only if they fit naturally

Return ONLY valid JSON — no markdown fences, no prose — matching this schema:
{
  "relevant": <true|false>,
  "reasoning": "<one sentence explaining why relevant or not>",
  "reply": "<reply text if relevant, or null if not>"
}
"""

# --------------------------------------------------------------------------- #
# Core function
# --------------------------------------------------------------------------- #


def analyze_tweet(tweet: str) -> dict:
    client = OpenAI()

    response = client.chat.completions.create(
        model="gpt-4o",
        max_tokens=512,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "tweet_analysis",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "relevant": {"type": "boolean"},
                        "reasoning": {"type": "string"},
                        "reply": {
                            "anyOf": [{"type": "string"}, {"type": "null"}]
                        },
                    },
                    "required": ["relevant", "reasoning", "reply"],
                    "additionalProperties": False,
                },
            },
        },
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f'Analyze this tweet:\n\n"{tweet}"'},
        ],
    )

    text = response.choices[0].message.content
    result = json.loads(text)

    result["_usage"] = {
        "input_tokens": response.usage.prompt_tokens,
        "output_tokens": response.usage.completion_tokens,
        "cached_tokens": response.usage.prompt_tokens_details.cached_tokens
        if response.usage.prompt_tokens_details
        else 0,
    }
    return result


# --------------------------------------------------------------------------- #
# Display helper
# --------------------------------------------------------------------------- #


def print_result(tweet: str, result: dict, expected: Optional[str] = None) -> None:
    u = result.get("_usage", {})
    cache_note = ""
    if u.get("cached_tokens"):
        cache_note = f"  cached={u['cached_tokens']}tok"

    predicted = "relevant" if result["relevant"] else "irrelevant"

    match_tag = ""
    if expected:
        expected_norm = "relevant" if expected.lower() == "relevant" else "irrelevant"
        match_tag = "  ✅ CORRECT" if predicted == expected_norm else "  ❌ WRONG"

    print(f"\n{'─' * 64}")
    print(f"TWEET    : {tweet[:120]}{'...' if len(tweet) > 120 else ''}")
    print(f"PREDICTED: {'✓ relevant' if result['relevant'] else '✗ irrelevant'}{match_tag}")
    if expected:
        print(f"EXPECTED : {expected}")
    print(f"REASONING: {result['reasoning']}")
    if result.get("reply"):
        print(f"\nREPLY:\n{result['reply']}")
    print(
        f"\n[in={u.get('input_tokens','?')} out={u.get('output_tokens','?')}{cache_note}]"
    )


# --------------------------------------------------------------------------- #
# Example tweets (used when no CLI argument is given)
# --------------------------------------------------------------------------- #

EXAMPLES = [
    # Should be RELEVANT
    "Spent 3 days tuning hyperparameters for my tabular classification "
    "model and still can't beat 0.82 AUC. ML is exhausting sometimes 😩",

    "Hot take: most Kaggle grandmasters will be automated away in 3 years",

    "Our team just released a new AutoML benchmark. Most tools still "
    "struggle with feature engineering on messy real-world data.",

    # Should be NOT RELEVANT
    "GPT-4 is so much better at writing code than Claude",

    "Just had the best ramen in Tokyo 🍜 life is good",
]


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def parse_tweets_file(path: str) -> list[dict]:
    """Parse tweets.txt with ####### separators and Expected label fields."""
    with open(path, encoding="utf-8") as f:
        content = f.read()

    blocks = re.split(r'\n\s*#{5,}\s*\n', content)
    entries = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue

        # Extract expected label
        label_match = re.search(r'Expected label:\s*(\S+)', block, re.IGNORECASE)
        expected = label_match.group(1).rstrip(".,") if label_match else None

        # Remove the expected label line
        text = re.sub(r'\n?\s*Expected label:.*$', '', block,
                      flags=re.IGNORECASE | re.MULTILINE).strip()

        # Strip leading "tweet N:" header added by user
        text = re.sub(r'^tweet\s+\d+:\s*', '', text, flags=re.IGNORECASE).strip()

        if text:
            entries.append({"text": text, "expected": expected})

    return entries


def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1].endswith(".txt"):
        path = sys.argv[1]
        entries = parse_tweets_file(path)
        print(f"Loaded {len(entries)} tweets from {path}\n")

        output_lines = []

        def tee(line: str = "") -> None:
            print(line)
            output_lines.append(line)

        for i, entry in enumerate(entries, 1):
            result = analyze_tweet(entry["text"])
            u = result.get("_usage", {})

            tee(f"\n{'─' * 64}")
            tee(f"TWEET #{i}: {entry['text'][:120]}{'...' if len(entry['text']) > 120 else ''}")
            tee(f"RELEVANT : {'✓ Yes' if result['relevant'] else '✗ No'}")
            tee(f"REASONING: {result['reasoning']}")
            if result.get("reply"):
                tee(f"\nREPLY:\n{result['reply']}")
            cache_note = f"  cached={u['cached_tokens']}tok" if u.get("cached_tokens") else ""
            tee(f"\n[in={u.get('input_tokens','?')} out={u.get('output_tokens','?')}{cache_note}]")

        # Write to result.txt
        result_path = "result.txt"
        with open(result_path, "w", encoding="utf-8") as f:
            f.write("\n".join(output_lines))
        print(f"\n✓ Results saved to {result_path}")

    elif len(sys.argv) > 1:
        tweet = " ".join(sys.argv[1:])
        result = analyze_tweet(tweet)
        print_result(tweet, result)
    else:
        print("No tweet provided — running built-in examples.\n")
        for tweet in EXAMPLES:
            result = analyze_tweet(tweet)
            print_result(tweet, result)


if __name__ == "__main__":
    main()
