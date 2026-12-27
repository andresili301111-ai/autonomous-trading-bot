-- Remove legacy paper-trading state. The live runtime no longer simulates fills.
DROP TABLE IF EXISTS paper_fills;
DROP TABLE IF EXISTS paper_sessions;
