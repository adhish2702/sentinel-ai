<!-- Reviewed definitions and methods shown to users by the football analyst.
Format: "## kind:slug | Title | alias; alias". Figures that change with training or data are generated
elsewhere (documents.py), so nothing here goes stale silently. -->

## glossary:xg | Expected goals (xG) | xg; expected goals; expected goal; x g; chance quality; what is xg; npxg; non-penalty xg

Expected goals (xG) is the probability that a shot becomes a goal, from 0 to 1, judged from similar shots in the past. It looks at the situation when the ball is struck: distance and angle to goal, body part, the type of pass or set piece before it, and the defenders and goalkeeper in the way. A penalty is worth a little under 0.8, a shot from outside the box usually only a few hundredths. Adding up the xG of all shots shows how many goals the chances were worth, which describes a performance better than the score of a single match. Non-penalty xG (npxG) leaves penalties out. The xG shown for players and matches is the value published by StatsBomb; SENTINEL AI also trains its own xG model and shows it next to the published value.

## glossary:xa | Expected assists (xA) | xa; expected assists; expected assist

Expected assists (xA) credit a pass with the xG of the shot that it led to. A player who sets up many good chances has a high xA even when team-mates miss them, so xA measures creation, while assists also depend on finishing.

## glossary:finishing | Finishing, over- and underperforming xG | overperform; underperform; overperformance; finishing; goals minus xg; lucky; clinical

A player or team that scores more goals than its xG is said to overperform. Over a single season this is mostly chance: few players repeat a large overperformance year after year. Treat goals well above xG as good finishing plus luck, and expect part of it to disappear.

## glossary:percentile | Percentiles | percentile; percentiles; 90th percentile

A percentile says how many comparable players a value beats. The 90th percentile for key passes means the player made more key passes per 90 minutes than about 90 percent of the players in the same position group. Goalkeepers, defenders, midfielders and forwards are ranked separately, and only players with at least 900 minutes are included. For measures where less is better, such as turnovers, the scale is turned round so that a high percentile is always good.

## glossary:per90 | Per 90 minutes | per 90; per90; p90; per ninety; per 90 minutes

Per-90 values divide a count by the minutes played and multiply by 90, so that a substitute and a regular starter can be compared. They become unreliable with little playing time, which is why rankings require at least 900 minutes, the equivalent of ten full matches.

## glossary:ppda | PPDA and pressing | ppda; pressing; passes per defensive action; pressing intensity; how hard a team presses

PPDA stands for passes allowed per defensive action. It counts the passes the opponent plays in its own 60 percent of the pitch and divides them by the duels, interceptions, blocks and fouls the pressing team makes there. A low PPDA means intense pressing high up the pitch, a high PPDA means the team waits further back.

## glossary:progressive | Progressive passes and carries | progressive pass; progressive passes; progressive carry; progressive carries; ball progression

A progressive pass or carry moves the ball at least 25 percent closer to the opponent's goal. Completed progressive passes and progressive carries show who moves the team forward, not just who keeps the ball.

## glossary:key-pass | Key passes | key pass; key passes; chances created; chance creation

A key pass is a pass that leads directly to a shot by a team-mate. If the shot is scored the pass is also an assist.

## glossary:elo | Elo rating | elo; elo rating; elo ratings; team strength; rating points; team rating

Elo is a running strength rating. After every league match the winner takes points from the loser: more for beating a stronger side and more for a big win, with home advantage taken into account. An average team in each league sits at 1500. The leagues never meet in this data, so Elo can compare Arsenal with Chelsea, but not Arsenal with Barcelona.

## glossary:form | Recent form | form; recent form; points per game; momentum

Form is measured over the last league matches, usually 5 or 10, as points per match (3 for a win, 1 for a draw), goals scored and goals conceded. Ten matches is a small sample, and form does not account for the strength of the opponents, so it is best read together with the Elo rating.

## glossary:shap | SHAP explanations | shap; shapley; shap values; feature contributions; why did the model predict

SHAP splits a single prediction into contributions of the inputs. Each contribution says how far one input, such as the Elo gap, moved the prediction away from the average prediction. Contributions add up to the final output. They describe what the model did with its inputs; they do not prove that an input causes a result.

## glossary:lime | LIME explanations | lime; local surrogate

LIME explains one prediction by changing the inputs slightly many times and fitting a simple linear model to the answers. It is an independent check on SHAP: when both name the same main factors, the explanation is more trustworthy.

## glossary:log-loss | Log loss | log loss; logloss; cross entropy

Log loss judges probabilities, not only the predicted winner. A confident wrong prediction costs a lot, a cautious one less. Lower is better. Always predicting equal chances for home win, draw and away win gives a log loss of about 1.10, so a useful model has to stay below that and below the long-run outcome frequencies.

## glossary:brier | Brier score | brier; brier score

The Brier score is the average squared distance between the predicted probabilities and what happened. Lower is better.

## glossary:calibration | Calibration | calibration; calibrated; calibration error; ece; expected calibration error

A model is well calibrated when its probabilities come true at the stated rate: of all matches given a 60 percent home win chance, about 60 percent should end in a home win. The expected calibration error (ECE) summarises the average gap; closer to zero is better.

## method:prediction | How match predictions work | how do predictions work; how are predictions made; prediction method; match outcome model; how does the model predict; how do you predict

The match outcome model gives probabilities for a home win, a draw and an away win. Its inputs use only information from before the match: Elo ratings, attack and defence ratings, points and goals over the last 5 and 10 league matches, results at home and away, rest days, and earlier meetings. Several algorithms are trained on the same inputs and compared; the best one on later seasons becomes active. A separate goals model gives expected goals and likely scorelines. Betting odds are never used.

## method:evaluation | How the models are tested | evaluation; how are the models tested; how do you measure accuracy; test set; training period; validation; backtest; data leakage

Models are always tested on matches that were played after the ones they learned from. For match outcomes, seasons up to 2021/22 are used for training, 2022/23 and 2023/24 to choose the algorithm and calibrate it, and seasons from 2024/25 on are scored once at the end. Shuffling matches at random would let the model learn from the future and make it look better than it is.

## method:limits | What the models cannot know | limitations; limits; weaknesses of the model; reliability; reliable; can i trust; trust the predictions; what is missing; why was the prediction wrong

Football results are hard to predict: draws and upsets are common, and even good models name the right outcome only about half the time. The models do not know line-ups, injuries, suspensions, transfers, managers, weather or motivation, and they do not see cup or European matches. Results after the last loaded match are unknown. Newly promoted teams start with a default strength. A probability is an estimate, never a guarantee.

## method:betting | Betting | betting; bet; odds; gambling; stake; wager; tips

SENTINEL AI does not give betting advice. Its probabilities are statistical estimates for analysis, they are wrong often, and nothing here shows that they beat a bookmaker's prices. The data contains no betting odds, so no comparison with the market is possible.

## method:rating | Match rating | match rating; player rating; rating out of 10; how is the rating calculated; how are match ratings computed

The match rating runs from 0 to 10 and is a fixed formula, not a trained model. Everyone starts from the same base value a little above 6. Points are then added or taken away for scoring, chance creation, moving the ball forward, keeping the ball, defending, discipline and, for goalkeepers, saves and goals prevented. Each action is compared with what is typical for the position in the same number of minutes, and every component has a maximum effect, so one statistic cannot decide the rating. Players with less than 15 minutes are not rated. It sees only actions on or near the ball, so good positioning goes unnoticed.

## method:score | Performance score | performance score; score out of 100; how is the performance score calculated; how are scores computed; overall score

The performance score runs from 0 to 100 and summarises a player's season within his position group. It is a weighted average of components such as goal threat, chance creation, ball progression, ball retention, defensive work, pressing and aerial play, each built from percentiles of per-90 statistics. The weights depend on the role: a striker is judged mostly on goal threat, a centre back mostly on defending and aerial play, a goalkeeper mostly on shot stopping. Only players with at least 900 minutes get a score. It reflects one season of output and does not adjust for the strength of team-mates, so it is not a ranking of talent.

## method:similarity | Similar players | similar players; similarity; how is similarity calculated; player similarity; recommendation

Two players are similar when their statistics per 90 minutes have the same shape: where they touch the ball, how they pass, dribble, shoot and defend. Each statistic is standardised within the position group and the two profiles are compared by cosine similarity, from 0 to 1. Similarity describes style and level of output in one season. It says nothing about age, price or availability, which are not in the data.

## method:clusters | Playing styles | playing style; playing styles; clusters; cluster; k-means; player types; roles

Playing styles are groups found by K-means clustering of standardised playing statistics, separately for goalkeepers, defenders, midfielders and forwards. Each group is named after the traits that stand out at its centre, for example ball-winning midfielder or touchline winger. The player map shows the same statistics reduced to two dimensions with principal component analysis (PCA). Players near the edge of a group can fit two styles.

## method:hidden-value | Hidden value index | hidden value; hidden gems; undervalued; underrated; hidden value index; bargains

The hidden value index looks for strong output with little attention. It combines a player's underlying performance, without goals and assists, with low exposure: a weaker team, fewer minutes and modest headline numbers. It is not a transfer value, because the platform has no prices, wages, ages or contract data. Use it as a list of players worth watching.

## method:anomalies | Unusual performances | anomaly; anomalies; unusual performances; outliers; isolation forest; autoencoder

Unusual performances are found by two methods: an isolation forest, which isolates rare combinations of statistics, and an autoencoder, a neural network that fails to reproduce patterns it has rarely seen. A high score means unusual, which can be exceptional, poor or simply different. An anomaly is a reason to look closer, not proof of anything, and in particular not evidence of match-fixing or injury.

## method:video | Video analysis | video; video analysis; tracking; yolo; bytetrack; player tracking; computer vision

Video analysis finds players and the ball in uploaded footage with an object detector and follows them from frame to frame. Tracks have anonymous numbers: the system does not recognise who a player is, and tracks can break when players cross or leave the picture. Video results are separate from the season statistics and are not used by the analyst.

## method:sources | Data sources and licences | data source; data sources; where does the data come from; source of the data; statsbomb; openfootball; licence; license

Match results come from openfootball, which is in the public domain. Event data (every shot, pass and pressure, with xG) comes from StatsBomb Open Data, which is licensed for research and personal analysis only: no commercial use and no redistribution of the raw data. The open event release has no complete Bundesliga season, so Bundesliga players cannot be analysed.

## method:tables | How league tables are computed | league table; standings; how are standings computed; table calculation; point deductions

League tables are computed from the results: 3 points for a win and 1 for a draw, then goal difference, then goals scored. Official point deductions and head-to-head tie-breaks, which decide equal points in Spain and Italy, are not applied, so a few positions can differ from the official table.

## method:analyst | How this analyst answers | how do you work; who are you; what are you; are you an ai; how do you answer; can you make mistakes

The analyst turns a question into fixed, read-only database queries and searches of indexed documents, and shows the data behind every answer as numbered sources. Figures always come from those queries. When a language model is configured it writes the text around them, and every number it writes is checked against the sources. Without one, answers are composed from fixed sentence patterns.
