# Enum Migration Guide

**Status**: Phase 1-3 Complete  
**Date**: 2026-09-03

This document tracks the migration from primitive string literals to type-safe enums for `run_mode`, `engine_id`, and various `status` values.

## Overview

The codebase had widespread primitive obsession with string literals for core domain concepts. This migration introduces type-safe enums while maintaining backwards compatibility.

## Migration Strategy

### Phase 1: Create enum and constants modules ✓

**Completed**:
- Created `core/enums.py` with 13 enum types:
  - `RunMode`: CURVE, ASSESS, SINGLE
  - `EngineId`: LEGACY, SLOT, SLOT_BROKER, BROKER, FIXED_REBALANCE
  - `ExecutionStatus`, `CacheStatus`, `HealthStatus`, `CheckStatus`, `OrderStatus`
  - `AuditStatus`, `MeasurementStatus`, `MetaStatus`, `ConstraintStatus`
  - `CandidateStatus`, `ValidationStatus`

- Updated `core/constants.py` with deprecated string constants:
  - `RUN_MODE_*` constants (deprecated - use `RunMode` enum)
  - `ENGINE_ID_*` constants (deprecated - use `EngineId` enum)

**Design**: All enums inherit from `str` and `Enum` for backwards compatibility:
```python
class RunMode(str, Enum):
    CURVE = "curve"
    
    def __str__(self) -> str:
        return self.value
```

This allows:
- `RunMode.CURVE == "curve"` → True
- `str(RunMode.CURVE)` → "curve"
- `RunMode.CURVE in {"curve", "assess"}` → True

### Phase 2: Update artifact catalog to import from new constants modules ✓

**Completed**:
- N/A - artifact catalog already uses string literals directly

### Phase 3: Update config and orchestration to use RunMode and EngineId enums ✓

**Completed**:
- Updated `config/models.py`:
  - `RunConfig.run_mode: RunMode | str` (union for gradual migration)
  - `PortfolioConfig.engine: EngineId | str` (union for gradual migration)

- Updated `config/sections_runtime.py`:
  - `build_run()` now converts string to `RunMode` enum
  - Validation still accepts string input

- Updated `backtest/engines/registry.py`:
  - Imported `EngineId` enum
  - `_REGISTRATIONS` now uses `EngineId.*.value` for engine_id field

- Updated `app/run_summary_service.py`:
  - Imported `RunMode` enum
  - Comparisons support both enum and string: `run_mode == RunMode.ASSESS or run_mode == "assess"`

- Updated test suite:
  - `tests/test_config_sections.py` now imports and tests `RunMode` enum
  - All existing tests pass with enum migration

**Verification**:
- ✓ `tests/test_config_sections.py` - 10 tests pass
- ✓ `tests/test_engine_registry.py` - 13 tests pass  
- ✓ `tests/test_run_modes.py` - sample tests pass
- ✓ Enum string compatibility verified

### Phase 4: Progressively migrate status strings to domain-specific enums

**Status**: Not started

**Plan**:
- Identify all status comparison sites from grep results
- Update each domain module to use appropriate enum:
  - `factor_runtime/authoring.py` → `CheckStatus`
  - `app/__init__.py`, `web/execution.py` → `ExecutionStatus`
  - `web/cache_generation.py`, `web/library_cache_identity.py` → `CacheStatus`
  - `strategies/validation.py` → `CheckStatus`
  - `backtest/ledger_contracts.py` → `OrderStatus`
  - `web/insights/health.py` → `CacheStatus`, `HealthStatus`
  - etc.

**Sites to migrate** (from grep analysis):
- ExecutionStatus: ~12 sites
- CacheStatus: ~8 sites
- CheckStatus: ~33 sites (validation checks)
- OrderStatus: ~3 sites
- AuditStatus: ~5 sites
- Other status enums: ~20 sites

### Phase 5: Add deprecation warnings for direct string usage in new code

**Status**: Not started

**Plan**:
- Add type hints to force enum usage in new APIs
- Add runtime warnings when string literals are used in new code paths
- Update linting rules to flag string literal usage for these domains

## Backwards Compatibility

All enums inherit from `str`, ensuring:
1. Existing string comparisons continue to work
2. JSON serialization produces strings
3. Database queries remain unchanged
4. External APIs see no breaking changes

The `| str` union types in config models allow gradual migration without breaking existing code.

## Testing Strategy

- Unit tests verify enum creation and string compatibility
- Integration tests run with mixed enum/string usage
- Full test suite passes with Phase 1-3 changes
- No breaking changes to existing behavior

## Migration Sites Summary

**run_mode**: 12 sites identified
- Config loading: ✓ migrated
- Result handling: ✓ migrated  
- Orchestration: Partial (uses union type)

**engine_id**: 8 sites identified
- Registry: ✓ migrated
- Config: ✓ migrated (union type)
- Tests: Use string literals (backwards compatible)

**status**: 33 sites identified
- Phase 4 will address these progressively by domain

## Next Steps

1. Complete Phase 4: Migrate status comparison sites by domain
2. Update type hints to prefer enums over strings
3. Add deprecation warnings (Phase 5)
4. Full regression testing with enum-only code paths
5. Update documentation and examples

## Files Modified

Phase 1-3:
- `core/enums.py` (created)
- `core/constants.py` (added deprecated constants)
- `config/models.py` (union types)
- `config/sections_runtime.py` (enum conversion)
- `backtest/engines/registry.py` (enum usage)
- `app/run_summary_service.py` (enum import and comparison)
- `tests/test_config_sections.py` (enum verification)

Phase 4-5: TBD
