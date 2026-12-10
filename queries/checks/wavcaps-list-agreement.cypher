// Does WavCaps's ub8k_esc50_vggsound list hold exactly the recordings we derive? listed: Freesound recordings on
// the list. derived: recordings with an ESC-50 or UrbanSound8K clip and a WavCaps FreeSound clip. both: on both.
MATCH (sw:Split)<-[:IN_SPLIT]-(w:Clip)-[:CUT_FROM]->(r:Recording)<-[:CUT_FROM]-(b:Clip)-[:IN_SPLIT]->(sb:Split)
WHERE sw.name = 'wavcaps_fs' AND sb.name IN ['esc50', 'us8k']
OPTIONAL MATCH (l:ExclusionList)-[x:LISTS]->(r)
WHERE l.name = 'ub8k_esc50_vggsound'
WITH count(DISTINCT r) AS derived, count(DISTINCT CASE WHEN x IS NULL THEN null ELSE r END) AS both
MATCH (l2:ExclusionList)-[:LISTS]->(r2:Recording)
WHERE l2.name = 'ub8k_esc50_vggsound'
RETURN count(DISTINCT r2) AS listed, derived, both;
