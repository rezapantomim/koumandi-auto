# Thumbnails of the long videos (2026-12-25)

Evidence: breakout videos of small channels, thumbnail swaps after which views at least doubled (vidIQ), and strong vs. weak videos of
the largest Persian channel found in this niche. It is correlation, not proof: our own long videos had only 3-74 views, too few to judge.
In common: ONE huge subject (an animal's face, an object), one line of 2-4 big words, often yellow with a black outline. Swaps that
helped made the picture simpler, moved closer, or put two opposites side by side. No collage, circles, small captions or logo.

## How to fill it in an episode
- `thumb.heroes`: 1 picture (a face or object that fills the frame, eyes visible) or 2 pictures that contradict each other
  (first = right half). `id` = a picture of this episode; `x`/`y` = focus in %, `zoom` 1-2.
- `thumb.text`: `top`, or `bottom` when the head or eyes are at the top. Text must never cover the eyes.
- `thumb.arrow`: only when the viewer must notice one odd thing; the tip (`x`, `y` in %) must not cover the face.
- `thumb_text`: 2-4 spoken words that open a question or state something hard to believe. It must be true in the video and must
  not repeat the title word for word. `thumb_highlight`: its strongest word (shown in white).
- Look at the result: `gh workflow run thumbs.yml -f mode=build -f ids="<id>"` (artifact `thumbs`), also at phone size.
