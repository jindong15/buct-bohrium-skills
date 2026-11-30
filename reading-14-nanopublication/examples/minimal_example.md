# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/ingest_paper_sources.py" --input-dir /input --out-dir /app/work/np
# Author atomic claims -> /app/work/np/nanopubs_input.json & /app/output/result.json
python3 "$SKILL_DIR/scripts/nanopub_build_and_validate.py" \
  --source-index /app/work/np/source_index.json \
  --nanopubs /app/work/np/nanopubs_input.json \
  --export-dir /app/output \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/np/validation_report.json
```

## Illustrative TriG Output (`[EXAMPLE]`)
```turtle
ex:np_001_Head {
  ex:np_001 a np:Nanopublication ;
    np:hasAssertion ex:np_001_assertion ;
    np:hasProvenance ex:np_001_provenance ;
    np:hasPublicationInfo ex:np_001_pubinfo .
}
```
