# Zone Gauge S3 release-path pilot (Dev only)
 
Base: the Desktop-validated compact-readout fix c239b99. Pilot change: vendor the exact shared S3 formatter from pbi-visuals commit 072765d1 (SHA-256 5a95ea71d25d188111c4bebda19b6f91c58abf1a818029bf3ed901ee709646b0). No new rendering, capabilities, or settings change; the existing value/readout/axis/tooltip consume the vendored formatter. S3 uses decimal-text rounding below 1e15 and treats a supplied bare C as 0.00. It cannot infer a missing host format.
 
Existing S1/S2 escaped-literal behavior is unchanged by S3 but is not approved against main in tests/formats.py. For 0.25 and escaped literal mask 0.0\%, certified main paints 25.0%, both c239b99 and S3 paint 0.3%; at explicitly set two decimals the outputs are 25.00% vs 0.25%. Recommend literal treatment because the percent sign is escaped, matching the semantics of an already accepted quoted percent literal; obtain owner ruling before approval and keep the compatibility differences explicit.
 
Targeted Chromium compact fixture passes at 60/76/79 CSS px retaining 3.00 kPa… and full tooltip/ARIA/selection; prior notice cases and exact full-dial pixels at 80/110/400 widths pass vs e350fad. Run full renderer/format/scrollbar/legacy/mutation and final package gates; the pilot does not resolve earlier sample/report, readout, formatting or licensing questions. Native Desktop retest must confirm the exact Dev package under the 110×300 and 400×300 checklist fixture and safe formatting cases (including a matched native host measure).
 
Rollback: discard this isolated pilot branch/package, leaving c239b99, prior Desktop results and original/certification branches unchanged. No publisher, pricing, application or marketplace changes.
