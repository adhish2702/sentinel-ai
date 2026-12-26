# Project status, 26 December 2026

All planned parts are built and run together on the development machine. Nothing has been deployed.

## Milestones

| # | Milestone | State |
| --- | --- | --- |
| 1 | Data, schema, contracts | Done |
| 2 | API, dashboard, matches, players, prediction, comparison, analyst | Done |
| 3 | Model comparison, clustering, similarity, SHAP and LIME, outliers | Done |
| 4 | Deep learning and computer vision | Done, trained and run on the GPU |
| 5 | Generative AI | Done without a language model. The two provider adapters have only been tested against simulated replies |
| 6 | MLOps, CI, Docker, documentation | Done. GitHub Actions builds both Docker images, starts the whole stack and gets an answer from it |
| 7 | End-to-end verification | Done locally, see below |
| 8 | Phone: Android app, iPhone home screen | Built and checked in a simulated phone, not yet on a real one |

## What was checked

| Check | Result |
| --- | --- |
| Python tests | 501 passed, 0 failed |
| Frontend tests | 59 passed; type check, lint and production build clean |
| `scripts/dev.py up` | API, worker and frontend ready after 23 s, all stopped cleanly |
| Every address in a browser | Content on all of them, no unexpected errors |
| Journeys in a browser | Sign-in, prediction, scouting, player report, chat, dataset upload and import, video analysis, training, model switch, drift check |
| Analyst against SQL | 125 figures compared, 0 differ |
| Frontend types against the API | 63 schemas match |

How to repeat them: [docs/TESTING.md](docs/TESTING.md). Faults found and fixed on the way: [HEALTH_AUDIT.md](HEALTH_AUDIT.md).

## Known limits

- **Match prediction is no better than Elo ratings alone.** Log loss on unseen seasons is 0.9889 for both. The richer models
  add explanations, not accuracy. Line-ups, injuries and shot data for recent seasons would be needed to improve it.
- **Player data covers one season, 2015/16.** It is the only season for which whole leagues are published openly.
- **Video analysis gives tracks, not players.** One player can have several numbers, a number can jump to another player when two
  overlap, and some players get no team. The ball is found in about a quarter of the frames of the sample clip.
- **Without a language model the analyst follows fixed patterns.** It answers questions of known kinds and says so otherwise.
- **Two security advisories have no fixed release**: CVE-2026-92786 (LightGBM) and CVE-2026-137940 (Pillow). Neither can be
  reached here: the first needs a malicious model file and the app accepts none, the second needs `ImageMath`, which is not used.

## Not tested

- The Android app and the iPhone home-screen version on a real phone
- The Docker stack with data loaded and models trained. CI starts it empty
- The GPU image, and the workflow for slow tests
- A real language model (no key on this machine)
- Installation on another computer
- The DVC remote and the S3-compatible server of the Compose file. The app itself keeps uploads, videos and models on the local disk

## Next steps

1. Load the data and train the models inside the Docker stack on a machine that has Docker.
2. Add an API key and compare the analyst's answers with and without a language model.
3. Train the detector on football pictures (`computer_vision/detection/finetune.py`) to find the ball more often.
