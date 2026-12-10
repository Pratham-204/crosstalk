// 05. Which affected clips an exclusion list already covers. Joins only.

// Statement 1. WavCaps's three lists on the WavCaps rows of the matrix, and "wavcaps_any" for their union.
// covered counts the affected clips whose shared source is on the list.
MATCH (l:ExclusionList)
WHERE l.owner = 'WavCaps'
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:CUT_FROM]->(r:Recording)<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.name = 'wavcaps_fs' AND se.matrix_col = true
OPTIONAL MATCH (l)-[x:LISTS]->(r)
RETURN l.name AS list_name, l.owner AS owner, st.name AS train_split, se.name AS eval_split,
       count(DISTINCT e) AS eval_items_affected, count(DISTINCT CASE WHEN x IS NULL THEN null ELSE e END) AS covered
UNION ALL
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:CUT_FROM]->(r:Recording)<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.name = 'wavcaps_fs' AND se.matrix_col = true
OPTIONAL MATCH (l:ExclusionList)-[x:LISTS]->(r)
WHERE l.owner = 'WavCaps'
RETURN 'wavcaps_any' AS list_name, 'WavCaps' AS owner, st.name AS train_split, se.name AS eval_split,
       count(DISTINCT e) AS eval_items_affected, count(DISTINCT CASE WHEN x IS NULL THEN null ELSE e END) AS covered
UNION ALL
MATCH (l:ExclusionList)
WHERE l.owner = 'WavCaps'
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.name = 'wavcaps_as' AND se.matrix_col = true
OPTIONAL MATCH (l)-[x:LISTS]->(v)
RETURN l.name AS list_name, l.owner AS owner, st.name AS train_split, se.name AS eval_split,
       count(DISTINCT e) AS eval_items_affected, count(DISTINCT CASE WHEN x IS NULL THEN null ELSE e END) AS covered
UNION ALL
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.name = 'wavcaps_as' AND se.matrix_col = true
OPTIONAL MATCH (l:ExclusionList)-[x:LISTS]->(v)
WHERE l.owner = 'WavCaps'
RETURN 'wavcaps_any' AS list_name, 'WavCaps' AS owner, st.name AS train_split, se.name AS eval_split,
       count(DISTINCT e) AS eval_items_affected, count(DISTINCT CASE WHEN x IS NULL THEN null ELSE e END) AS covered;

// Statement 2. DCASE 2024's forbidden Freesound IDs on FSD50K eval and Clotho eval.
MATCH (l:ExclusionList)-[:LISTS]->(r:Recording)<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE l.name = 'dcase2024' AND se.name IN ['fsd50k_eval', 'clotho_eval']
RETURN l.name AS list_name, se.name AS eval_split, count(DISTINCT e) AS eval_items, count(DISTINCT r) AS sources
ORDER BY eval_split;
