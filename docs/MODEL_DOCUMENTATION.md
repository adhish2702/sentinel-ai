# Models

Figures are from the versions in use on 25 December 2026. The Models page always shows the current ones.
Player and shot models use the 2015/16 season only, because it is the only one published as whole leagues.

## Match result

| | |
| --- | --- |
| Question | Probabilities of a home win, a draw and an away win |
| Input | 37 features from earlier results: Elo ratings, attack and defence ratings, form, goals, head to head, league averages |
| Models | Logistic regression (in use), random forest, XGBoost, LightGBM, SVM. A Poisson model gives the likely scores |
| Split | By time. Trained on 16,565 matches, chosen on 2022/23 and 2023/24, tested on 3,743 matches since August 2024 |

| Model | Log loss | Brier | Right result |
| --- | --- | --- | --- |
| Random forest | 0.9887 | 0.5895 | 52.4% |
| XGBoost | 0.9887 | 0.5893 | 52.4% |
| **Logistic regression, in use** | 0.9889 | 0.5898 | 52.3% |
| Elo ratings only | 0.9889 | 0.5896 | 52.2% |
| SVM | 0.9894 | 0.5898 | 52.2% |
| LightGBM | 0.9895 | 0.5898 | 52.4% |
| Share of each result in the past | 1.0748 | 0.6506 | 43.1% |

- The model in use was chosen on the validation seasons. The test seasons played no part.
- It is **not clearly better than Elo ratings alone**: the 95% interval of the difference in log loss runs from -0.0033 to +0.0030.
- It hardly ever names a draw as the most likely result.
- Injuries, line-ups, transfers and cup matches are not in the data.

## Match result from recent form (LSTM)

The last 12 matches of both teams, average of three networks. Log loss 0.9888, right result 52.3% on the same 3,743 matches.
It never names a draw as the most likely result. The prediction page shows it next to the others; it is not the one in use.

## Expected goals

| | |
| --- | --- |
| Question | Probability that a shot becomes a goal |
| Input | What is known when the ball is struck: place, angle, body part, situation, positions of the other players |
| Model | LightGBM, 30,228 training shots |
| Test | 7,660 shots from other matches: log loss 0.2425, ROC AUC 0.818, calibration error 0.7% |
| Yardstick | StatsBomb's own values on the same shots: 0.2404 and 0.823 |

StatsBomb's model is slightly better, and it may have been trained on these very matches.

## Playing position from touch maps (CNN)

Names one of eight positions from where a player touches the ball. 1,670 players, five-fold cross-validation, every score for
players the network never saw. Right in 87.7% of cases, in the first two guesses in 96.1%.

A logistic regression on the same maps reaches 88.1% with a better log loss (0.333 against 0.349), so the network brings no gain here.

## Playing styles

k-means within each line of the team, 1,356 players with at least 900 minutes: 3 styles of goalkeeper, 5 of defender, 7 of midfielder,
6 of forward. The silhouette is 0.16, so the styles overlap and are descriptions, not sharp groups. When the
grouping is repeated on random samples of 80% of the players, the results agree with an adjusted Rand index of 0.70 to 0.79 (1 is identical).

## Outliers

| Model | Finds | Scope |
| --- | --- | --- |
| Isolation forest | Unusual player performances | 33,979 of at least 45 minutes, the rarest 1% kept |
| Isolation forest | Unusual matches | 1,517, the rarest 5% kept |
| Denoising autoencoder | Unusual combinations of figures | Explains 79% of the variance on unseen players, PCA 64% |

Nobody has labelled what is truly unusual, so accuracy cannot be measured. As a substitute, figures of different players were
swapped at random: the autoencoder tells such rows from real ones with ROC AUC 0.683, PCA with 0.652. That is a weak signal.
An outlier is rare in this data. It is never evidence of wrongdoing.

## Scores for players

The performance score, the hidden-value index and similarity are formulas, not trained models. The player page shows how each
performance score is made up. Hidden value compares output with exposure; there are no market values in the data and none are invented.

## Video

YOLO finds people and the ball, ByteTrack connects them between frames, kit colour separates the teams. The weights are the
published ones, trained on everyday pictures, not on football.

| Sample clip, 18 seconds | |
| --- | --- |
| Time on an RTX 4060 Laptop GPU | 1 min 12 s |
| Tracks | 44, more than there are players on the pitch |
| Frames with the ball found | 27% |

- A track is not a player. After an overlap a player can get a new number, or two players can swap numbers. In the sample clip
  this happens several times.
- People whose shirt fits neither kit get no team. In the sample clip that is right for the referee and the goalkeeper, but two
  players in green also have none.
- On a drawn clip with known movement, distances are within 2%. On real broadcasts accuracy has not been measured.
- `computer_vision/detection/finetune.py` trains the detector on football pictures. It has not been used: no suitable data set was at hand.

## AI analyst

Figures come from fixed, read-only database queries, never from a language model. Text about methods is found with sentence
embeddings (all-MiniLM-L6-v2, FAISS) and keyword search. Without a language model the answers follow fixed patterns. With one,
every number in its answer must appear in the sources.

## Explanations

SHAP and LIME are computed separately and their agreement is shown. They describe what the model does, not what causes results.

## Training and versions

```bash
python -m mlops.train --pipeline all
```

Administrators can also start training on the Models page. Every run is stored in MLflow with its data version. One version per
model is in use; switching back to an earlier one is a click. The drift check compares recent matches with the training data.
