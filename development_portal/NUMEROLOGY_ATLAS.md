# Atlas Numerology

Read-only, optional part of the integrated suite. The original `numerology_project/content.py` and
`numerology_project/data.py` are not edited. A numeric catalogue selection is not a personal
calculation, and no birth date or profile is read. Archived claims are identified as such,
reproduced as plain escaped text, and are not presented as medical, psychological, financial,
career or relationship advice. No separate divination formula is added.

## Pages

- `/atlas` — nine archetype cards; animated decorative constellation with pause and reduced motion.
- `/atlas/numbers/1` through `/atlas/numbers/9` — exact existing titles, short descriptions and
  full archived texts; separately labelled values from the two archive tables; existing matrix
  term and corresponding historical exhibit link. Editorial questions do not depend on a date.
- `/atlas/lo-shu` — a fixed Lo Shu square as a mathematics exhibit: 9 numbers, 8 lines,
  sum 15. The browser highlights each line, rotates by 90°, and recalculates all eight displayed
  equalities; static sums are visible without JavaScript.
- `/atlas/arcana` — nine independently verified collection links; attribution, period and
  accession numbers; a museum timeline and clear separation of project associations from
  historical data. Abstract local marks are not reproductions of museum objects.

## Provenance

- Peter G. Brown, *The Magic Squares of Manuel Moschopoulos — Magic Squares before
  Moschopoulos*, Convergence (Mathematical Association of America, July 2012):
  https://old.maa.org/press/periodicals/convergence/the-magic-squares-of-manuel-moschopoulos-magic-squares-before-moschopoulos
  . Search index verified the square presentation; direct access to the former MAA host
  was unavailable in the current browser connector. The full text of the author-uploaded
  previous expanded paper, with the same historical section and figure 1, was verified at
  https://www.researchgate.net/publication/289254674_The_Magic_Squares_of_Manuel_Moschopoulos_A_Translation .
- MAA review of Frank J. Swetz's *Legacy of the Luoshu*:
  https://old.maa.org/press/maa-reviews/legacy-of-the-luoshu-the-mystical-mathematical-meaning-of-the-magic-square-of-order-three
- Tim Husband, *Before Fortune-Telling: The History and Structure of Tarot Cards*,
  The Metropolitan Museum of Art (April 8, 2016):
  https://www.metmuseum.org/perspectives/tarot-2
- The Met, *The World in Play: Luxury Cards*:
  https://www.metmuseum.org/exhibitions/listings/2016/world-in-play/exhibition-galleries
- Nine Met collection records (ids and full links in `numerology_atlas.py`): 981620,
  979675, 979648, 979117, 979670, 978999, 979075, 979152, 979650.

The cultural context is editorial paraphrase, with links; museum imagery is not copied.
The website runs without external requests, storage, CDN, JavaScript libraries or WebGL.

## Integration

Root app factory registers `numerology_atlas.register(app, db)`; the callback does not use
the database and all routes reject access if `SUITE_ENABLED` is false. The isolated original
portal is unchanged. Publish only after normal CI and mobile/browser checks.
