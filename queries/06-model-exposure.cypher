// 06. What each model's stated training data shares with the benchmarks it reports. Joins only.
// $model is a model name, or null for every model. Each statement is narrowed by it.
//
// A benchmark clip is affected through a training split when its source, the Freesound recording or the YouTube
// video, also has a clip in that split. This is the level of queries 01 and 02. A split is never compared with
// itself. Sources on a list the model APPLIED are left out of every count.

// Statement 1. One row per TRAINED_ON edge and benchmark the model reports, zeros included. A model that reports
// two metrics on one benchmark still gets one row per edge. edge_id is the models.csv line of the training claim.
// Each pair of benchmark and training split is counted once, then joined back to every model that has it. A
// benchmark and a training split of different families cannot share a source, so those pairs are not walked.
// A clip has one source, so the count less the clips whose source is on a list the model applied is exact.
MATCH (m:Model)-[:REPORTS]->(b:Split)
WHERE $model IS NULL OR m.name = $model
MATCH (m)-[:TRAINED_ON]->(s:Split)
WITH DISTINCT b, s
OPTIONAL MATCH (b)<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM|FROM_VIDEO]->(src)<-[:CUT_FROM|FROM_VIDEO]-(:Clip)-[:IN_SPLIT]->(s)
WHERE s.name <> b.name AND s.family = b.family
WITH b, s, count(DISTINCT e) AS shared
MATCH (m:Model)-[t:TRAINED_ON]->(s)
WHERE $model IS NULL OR m.name = $model
MATCH (m)-[:REPORTS]->(b)
OPTIONAL MATCH (m)-[:APPLIED]->(l:ExclusionList)
OPTIONAL MATCH (l)-[:LISTS]->(x)<-[:CUT_FROM|FROM_VIDEO]-(xe:Clip)-[:IN_SPLIT]->(b),
               (x)<-[:CUT_FROM|FROM_VIDEO]-(:Clip)-[:IN_SPLIT]->(s)
WHERE s.name <> b.name
WITH m, t, b, s, shared, count(DISTINCT xe) AS listed
RETURN m.name AS model, b.name AS benchmark, t.edge_id AS edge_id, s.name AS train_split, t.status AS status,
       t.coverage AS coverage, t.exposure_type AS exposure_type, shared - listed AS affected,
       b.size AS benchmark_size, t.quote AS quote, t.url AS url
ORDER BY model, benchmark, edge_id, train_split;

// Statement 2. One row per model and benchmark it reports. high is the union over every TRAINED_ON split. low is
// the union over the splits that have at least one edge with status confirmed and coverage full. cleaned says the
// model has a CLEANED_AGAINST edge to the benchmark. The row carries the paper's own statement on overlap.
MATCH (m:Model)-[:REPORTS]->(b:Split)
WHERE $model IS NULL OR m.name = $model
OPTIONAL MATCH (m)-[k:CLEANED_AGAINST]->(b)
WITH m, b, count(k) > 0 AS cleaned
OPTIONAL MATCH (b)<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM|FROM_VIDEO]->(src)<-[:CUT_FROM|FROM_VIDEO]-(:Clip)-[:IN_SPLIT]->(s:Split)<-[t:TRAINED_ON]-(m)
WHERE s.name <> b.name AND s.family = b.family
OPTIONAL MATCH (m)-[:APPLIED]->(l:ExclusionList)-[:LISTS]->(src)
RETURN m.name AS model, b.name AS benchmark,
       count(DISTINCT CASE WHEN l IS NULL AND t.status = 'confirmed' AND t.coverage = 'full' THEN e ELSE null END) AS low,
       count(DISTINCT CASE WHEN l IS NULL THEN e ELSE null END) AS high,
       b.size AS benchmark_size, cleaned, m.overlap_statement AS overlap_statement,
       m.overlap_statement_url AS overlap_url
ORDER BY model, benchmark;

// Statement 3. The strip: who already removed overlapping clips. target is an exclusion list for APPLIED and a
// benchmark split for CLEANED_AGAINST.
MATCH (m:Model)-[x:APPLIED|CLEANED_AGAINST]->(target)
WHERE $model IS NULL OR m.name = $model
RETURN m.name AS model, type(x) AS edge, target.name AS target, x.quote AS quote, x.url AS url
ORDER BY model, edge, target;

// Statement 4. One row per number a paper reports, with the paper's own label on it when it has one. setting
// tells apart several numbers on one benchmark, so the rows of one metric are in setting order.
MATCH (m:Model)-[x:REPORTS]->(b:Split)
WHERE $model IS NULL OR m.name = $model
RETURN m.name AS model, b.name AS benchmark, x.metric AS metric, x.value AS value, x.setting AS setting,
       x.caveat AS caveat, x.quote AS report_quote, x.url AS report_url
ORDER BY model, benchmark, metric, setting, value;
