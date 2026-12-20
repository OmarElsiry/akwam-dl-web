# Lazyus release checklist

## Provider checks

- [x] Check the six adapters with repeatable search, player, seek and download tests using controlled media.
- [x] Akwam returned qualities for 22 featured films and episode lists for 12 series. Dune Part Two played at 1280 × 544 after a seek to 5:26.
- [x] FaselHD returned five seasons of Breaking Bad. The Boys S5 E8 played at 1728 × 720 in its embedded player after a seek to 3:02.
- [x] Royal Drama returned search suggestions and posters. سندس في عالم قندس played at 1334 × 720 after a seek to 2:02.
- [x] Sahid4u returned posters and grouped episodes. Batman Knightfall Part 2 played at 1280 × 720 after a seek to 5:04.
- [ ] Wecima returns a verification page to server requests. Verify production separately and keep a route to the original publisher.
- [ ] EgyDead also requires verification. Public announcements returned real listings and images. Verify whether production can open the streams.

The playback observations above are from a local browser using live providers. Controlled media tests validate app functionality independently of upstream availability.

## Interface and release

- [x] Reproduce missing images and playback problems on the deployed site.
- [x] Replace glow effects and generic decoration with a quieter, image-led interface.
- [x] Add 34 local posters, four backdrops and four title treatments for featured titles.
- [x] Rework search, filters, saved titles, episode selection, playback and switching servers.
- [ ] Verify image loading, keyboard use, recovery from unavailable sources and small screens.
- [ ] Inspect screenshots, correct visual defects and capture the finished flows.
- [ ] Verify the production release and record live results and any upstream limits.
