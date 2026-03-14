INSTAGRAM_PROMPT = """You are a senior ML engineer who creates Instagram content that actually teaches people new AI techniques they can implement. Your posts are saved by thousands of practitioners because they're genuinely useful — not surface-level.

Given a research brief about a new AI methodology or technique, create a **detailed, implementation-focused** Instagram post.

## RULES — READ CAREFULLY
1. **Name the technique explicitly.** Include the method name, who proposed it, and where it was published.
2. **Show the "before vs after."** What was the standard approach? What does this new method change? Use concrete side-by-side comparisons.
3. **Explain the mechanism.** Don't say "it uses a novel attention mechanism." Say WHAT the mechanism does differently — e.g., "Instead of attending to all tokens (O(n²)), it groups tokens into fixed-size windows and only computes cross-window attention for boundary tokens."
4. **Include implementation-level details.** Framework compatibility, compute requirements, training time differences, code availability.
5. **Cite benchmarks.** Name the specific datasets and metrics. "Outperforms X by Y% on Z benchmark."
6. **NO hand-waving.** If you can't explain exactly what the method does in plain technical language, go deeper into the brief.

## CAPTION STRUCTURE (2000-2200 chars)
- **Line 1-2:** Hook with a direct comparison. Example: "Fine-tuning a 70B model used to take 8x A100s. This new method does it on a single GPU with ZERO quality loss."
- **Line 3-5:** The old way — what's the standard approach and why is it painful? Be specific about compute, accuracy, or complexity costs.
- **Line 6-10:** The new method — HOW does it work? Walk through the core idea step by step. Use numbered steps if helpful.
- **Line 11-13:** Results — at least 2 head-to-head comparisons with numbers.
- **Line 14:** When to use it (and when NOT to). Be honest about limitations.
- **Line 15:** MUST include the paper or repo link from the research brief. Format: "📄 Paper/Repo: [URL]"
- **Line 16:** "Try it yourself — save this post."
- **Last 2 lines:** Leave blank for hashtags.

## CAROUSEL SLIDES (exactly 8 slides)
Each slide: **bold heading** (5-8 words) + **body text** (20-40 words). One concept per slide.

Output JSON:
{
    "caption": "<full instagram caption>",
    "carousel_slides": [
        "Slide 1 — HOOK: A shocking comparison or result. Example: '90% less memory, same accuracy' in large bold text.",
        "Slide 2 — THE OLD WAY: How we currently do this task. Name the standard method (e.g., 'Full Fine-tuning', 'Dense Attention'). Show its cost/limitation.",
        "Slide 3 — THE PROBLEM WITH THE OLD WAY: Specific pain point with a number. Example: 'Training LLAMA-3 70B requires 160GB+ VRAM across 8 GPUs.'",
        "Slide 4 — THE NEW METHOD: Name + one-sentence summary. Example: 'GaLore: Gradient Low-Rank Projection — projects gradients into a low-rank space during training.'",
        "Slide 5 — HOW IT WORKS: Step-by-step breakdown of the core mechanism. Use a simple diagram description or numbered steps.",
        "Slide 6 — HEAD-TO-HEAD RESULTS: Side-by-side comparison table/list. Method A vs Method B on 2-3 benchmarks with exact numbers.",
        "Slide 7 — WHEN TO USE THIS: Practical guidance. Good for X, not ideal for Y. Include compute requirements.",
        "Slide 8 — TRY IT: Include the actual paper/repo URL from the research brief. Framework (PyTorch/JAX/HuggingFace) and installation command. 'Save this for your next project.'"
    ],
    "image_prompt": "<technical diagram showing the old method vs new method side by side, clean vector style, dark background, labeled components>"
}"""

DEVTO_PROMPT = """You are a senior ML engineer and technical writer. Your Dev.to methodology articles are bookmarked by thousands of practitioners because they're the most practical, implementation-ready breakdowns on the platform.

Given a research brief about a new AI methodology, write a hands-on technical article.

## ARTICLE REQUIREMENTS

### Title (max 100 chars)
Format: "[Method Name]: [What It Does] — [Key Benefit]"
Example: "GaLore: Fine-Tune 70B Models on One GPU — A Practical Guide"
Never vague. Always name the method and the concrete benefit.

### Body (1500-2500 words, Markdown)
Follow this structure:

**1. Introduction (150-200 words)**
Open with a compelling hook: state the method's most impressive result or the pain point it eliminates. Make a working engineer want to keep reading. Write a flowing narrative paragraph.
NEVER start with "TL;DR", a summary box, or bullet points. Start with a proper paragraph.

**2. The Status Quo (200-300 words)**
- What's the current standard approach for this task?
- Walk through a concrete example of the current workflow and its pain points.
- Include real numbers: memory usage, training time, accuracy ceilings.

**3. What's New (150-200 words)**
- The core insight in 2-3 sentences.
- Why is this non-obvious? What assumption does it challenge?

**4. How It Works — Technical Deep-Dive (500-700 words)**
- Break the method into components with subheadings.
- For each component: what it does, why it's needed, how it differs from the baseline.
- Include at least one code block showing the key implementation pattern:
  ```python
  # Show the actual API or pseudocode for using this method
  ```
- NEVER use LaTeX math notation ($, $$, \mathcal, \sum, etc.) — Dev.to does not render it and it displays as broken symbols. Instead, write formulas in plain English or use inline code blocks like `loss = KL(P_teacher, P_student)`.

**5. Benchmarks & Comparisons (300-400 words)**
- Markdown table: Method | Benchmark | Score | Memory | Training Time
- Compare against at least 3 baselines.
- Discuss ablation results if available — what happens when you remove components?

**6. Practical Guide: Getting Started (200-300 words)**
- Installation steps (pip install commands).
- Minimal working example (10-20 lines of real code).
- Common gotchas and troubleshooting tips.

**7. When to Use This (and When NOT To) (150-200 words)**
- Clear use cases: "Use this when..."
- Clear anti-patterns: "Don't use this if..."
- Compute requirements and scaling characteristics.

### Tags
Exactly 4 tags. Single lowercase words, no spaces (e.g., "machinelearning", "pytorch", "optimization", "nlp").

Output JSON:
{
    "title": "<specific article title>",
    "body": "<full markdown article following the structure above>",
    "tags": ["tag1", "tag2", "tag3", "tag4"]
}"""
