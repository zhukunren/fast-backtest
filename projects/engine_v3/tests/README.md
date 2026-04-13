# Engine V3 Tests

本目录保留 V3 独立子项目自己的 contract / benchmark / integration tests。

当前已覆盖：
- contract models
- dataset catalog / inspection / materialization planning
- materialized snapshot manifest summary inspection
- materialized slice plan generation
- columnar loader skeleton target resolution
- benchmark runner dry-run
- local benchmark single-workload execution entry
- local benchmark multi-workload batch execution
- local benchmark batch compare
- local benchmark leaderboard aggregation
- local benchmark baseline gate (including batch scoping)
- promotion candidates export
- validation payload export
- validation payload schema version and rules-template parsing
- benchmark workload selector
- template compiler placeholder
- fixture research execution
- batch research / artifact / run-record orchestration
- V2 placeholder bridge payload
- local CLI, including gate/promotion rules-file support

当前定位：
- 以 fixture / lightweight local contract 为主
- 还不覆盖真实列式数据面、正式 benchmark gate、真实 V2 execution adapter
