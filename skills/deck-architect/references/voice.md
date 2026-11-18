# Voice and the must-not-say list

## 1. Plain engineer voice

Write the way a senior engineer writes for colleagues. That applies to the slides, the notes and the blueprint.

- Short sentences, normal words, active voice. "The gateway reads the rule table", not "The rule table is leveraged to facilitate…".
- Facts over adjectives. Use a number or a field name in place of "efficient", "robust", "flexible" or "powerful".
- No marketing: no "seamless", "unlock", "game-changer", "cutting-edge", "best-in-class", no exclamation marks, and no promise slides.
- No emoji, ticks, crosses, stars or decorative arrows in text. Arrows are fine inside diagrams and code blocks.
- No bold chains. Use at most one bold phrase per line, and only for a term being introduced or a value that matters.
- No cross-reference noise like "(see section 4.2)" or "as discussed earlier". The room cannot click.
- No internal tracking IDs (requirement numbers, ticket IDs, finding IDs) unless the room uses them. Use the name of the thing.
- No hedging chains ("it may potentially be possible to…"). Say what is known, and list what is open as an open point.

## 2. The must-not-say list

Each deck has a list in its blueprint under `## Must not say`. It collects terms and phrasings that must not appear anywhere in the deck, including the speaker notes. Typical sources:

- the user's direct instructions ("no cost talk", "don't call it a fork", "no PRIV");
- the framing rules of the recipe (compare: no derivation words, no left-out lists; board: no internal names);
- confidentiality (code names, customer names, internal IDs);
- facts that are wrong in this context (a term the source uses differently).

Format: one item per bullet. A plain item matches the word or phrase, ignoring case, at word boundaries. An item between slashes is a regular expression, for example `/\bREQ-\d+\b/`. Add a short reason after ` -- ` when it helps the next editor:

```
## Must not say

- fork -- we present the new design, not a derivative of the old one
- /\b[A-Z]{2,4}-\d+\b/ -- internal requirement IDs
- small change -- no effort or cost language
```

`check_deck.py` reads this section and fails the deck on any match, in slides or notes. When the user corrects wording during the work, add the item to the list right away, so the correction is enforced and not just remembered.

## 3. Lint coverage

The checker flags emoji, decorative arrows and symbols outside code, marketing words, exclamation marks, bold chains and ID-like tokens. These are warnings, apart from the must-not-say list and emoji, which fail. A warning means "look at it", not "rewrite automatically".
