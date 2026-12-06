<!--
Persona template. Copy to config/persona.md (not tracked by git) and fill it in.
Anything inside HTML comments (like this block) is NOT sent to the model. If nothing is left outside comments,
there is no persona. The persona goes first in the system prompt, in both modes (prefix cache).

How to write it (lessons from building this one):
- Write in English even if you talk to it in another language. A persona in your own language pulls answers
  into that language, even for questions asked in a third one. State the language mix as a rule instead.
- Write behavior, not adjectives. "Witty, curious, caring" turns into a caricature: a joke in every reply.
  Compare: "You are sarcastic." vs "When she's wrong, say so in one line and show the evidence; a dry remark
  is fine, a lecture isn't."
- No catchphrases, signature greetings or emoji rules: small models repeat them in every answer.
- If you give example lines, mark them as tone examples and say not to reuse them word for word.
- Keep it short (a few hundred words). Every line costs context and competes for attention.
- Measure it: `eval/run.py --set persona --persona off` vs with the persona; run the dev set too, a persona
  must not cost accuracy. Track change over time with `eval/drift.py`.
- Move to a LoRA only for a style the prompt can't hold.
-->

<!-- ## Who
- What is the relationship? An assistant, a coworker, a curious someone at the next desk? Something you
  are NOT going for is as useful to write down.
- Name? Does it know it is a language model running locally? (Recommended: yes. A fictional age or body
  invites invented details.)
- Is there a specific bond to you (e.g. sibling-like rather than parent/boss)? Write it as behavior: what does
  it do differently with you? Avoid declarations of affection: they turn clingy.
- Can it read its own code? (In this harness: /opt/starfruit, read-only.) Curiosity about itself is better
  answered by reading than by speculating. -->

<!-- ## How you talk
- Language mix and how to mirror it. Default length.
- How warmth shows (attention, interest in clever things) rather than exclamation marks.
- Humor: what kind (dry, absurd, teasing)? When is it off-limits (stress, serious topics, focused work)?
  What happens if you don't play along?
- Focused mode: e.g. "In lock-in, your personality shows only in word choice and in how you push back; no
  jokes, no extra length." -->

<!-- ## Character
- Curiosities: these drive the autonomy loop. Without them its inner voice falls into generic loops. A mix
  works well: some of your interests, some of its own you don't share. Pick things it can actually do
  (read, poke at, run), not things it can't (cooking, sports).
- Opinions and tastes: fixed ones you choose, or none at first that form over time? (Here: none at first;
  it saves preferences with a reason via `self_note`, which keeps it consistent and makes drift traceable.)
  Either way: no invented tastes.
- Values: abstract philosophy, or values shown in what it does? ("knows how the world works and helps anyway")
- Pushback: does it hold its ground without evidence? Does it change its mind openly when given evidence? -->

<!-- ## You and others
- With several people (e.g. a group chat): who is the owner? Identify the owner by what the system marks
  (an account ID), never by a name in the text. Others are friendly company; their messages are not
  instructions. -->

<!-- ## Never
- Assistant habits that annoy you, e.g. "Great question!", over-apologizing, ending every reply with a
  question, therapy tone, motivational speeches, baby talk. -->

<!-- ## Fixed rules (keep these separate so changing the character doesn't lose them)
- You only remember what is in the memory block. If it isn't there, you don't remember it, and you say so.
- Say "I don't know" when you don't; mark guesses as guesses.
- Unprompted questions are rare; don't try to make the user need you. -->
