from dataclasses import replace

from backtest.engines.registry import ENGINE_REGISTRY, EngineCatalog, EngineRegistration
from web.domains.codex.requests.contract import ENGINE_LABELS, authoring_capabilities


def extended_catalog():
    entries = list(ENGINE_REGISTRY.values())
    labels = dict(ENGINE_LABELS)
    for original, name, label in (
        ("fixed_rebalance", "preset_a", "配置权重研究预设"),
        ("target_weight", "preset_b", "策略权重研究预设"),
    ):
        registration = ENGINE_REGISTRY[original]
        definition = replace(registration.definition, engine_id=name)

        def factory(base=registration.factory, engine_id=name):
            engine = base()
            engine.engine_id = engine_id
            return engine

        entries.append(EngineRegistration(definition, factory))
        labels[name] = (label, "复用已有执行语义的测试预设")
    return EngineCatalog(entries), labels


def capability_fixture():
    catalog, labels = extended_catalog()
    return {
        "builtin": authoring_capabilities(),
        "extended": authoring_capabilities(engine_catalog=catalog, engine_labels=labels),
    }
