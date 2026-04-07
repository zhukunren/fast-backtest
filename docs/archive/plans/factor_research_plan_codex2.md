1. 目标                                                                                                                                 
      5 +                                                                                                                                        
      6 +将当前项目升级为可支撑 1 区投稿的系统 / 应用型研究系统，而不是继续沿用朴素 LLM 多轮反馈自动优化的旧叙事。                               
      7 +                                                                                                                                        
      8 +核心方向：                                                                                                                              
      9 +- 面向 A 股量化研究的受约束策略生成与回测平台                                                                                           
     10 +- 以结构化诊断驱动代码局部修复                                                                                                          
     11 +- 以样本外稳健性为主目标                                                                                                                
     12 +- 将强 coding model 的能力差异做成系统级动作路由                                                                                        
     13 +                                                                                                                                        
     14 +2. 当前系统的起点                                                                                                                       
     15 +                                                                                                                                        
     16 +已有优势：                                                                                                                              
     17 +- A 股回测、TopN 组合、交易约束、运行元数据、批量评估链路完整                                                                           
     18 +- 已支持 qwen、openai/codex、anthropic/claude 等模型接入                                                                                
     19 +- 已有 editable 模板、AST 静态安全检查、迭代式回测闭环                                                                                  
     20 +- 已有若干强模型生成策略在本地跑出较好结果                                                                                              
     21 +                                                                                                                                        
     22 +当前关键缺口：                                                                                                                          
     23 +- 旧自动基线迭代增益弱，不足以支撑自动优化 agent 叙事                                                                                   
     24 +- 反馈机制过浅，主要是 metrics + failures 拼接回 prompt                                                                                 
     25 +- 受约束模板搜索空间偏窄，导致温度和多候选效果有限                                                                                      
     26 +- 验证目标偏 in-sample，样本外稳健性不足                                                                                                
     27 +- 缺乏任务级 benchmark、强模型对比、失败分析和统计显著性证据                                                                            
     28 +                                                                                                                                        
     29 +3. 推荐论文定位                                                                                                                         
     30 +                                                                                                                                        
     31 +Diagnostic-Driven Constrained Strategy Authoring and Robust Backtesting for Equity Factor Research                                      
     32 +                                                                                                                                        
     33 +推荐作为：                                                                                                                              
     34 +- 系统论文                                                                                                                              
     35 +- 应用 AI / FinTech 论文                                                                                                                
     36 +- 强模型协同研究平台论文                                                                                                                
     37 +                                                                                                                                        
     38 +不建议作为：                                                                                                                            
     39 +- 通用 autonomous trading agent                                                                                                         
     40 +- 纯方法创新型机器学习论文                                                                                                              
     41 +- 传统金融计量论文                                                                                                                      
     42 +                                                                                                                                        
     43 +4. 核心研究问题                                                                                                                         
     44 +                                                                                                                                        
     45 +- RQ1: 结构化诊断驱动的局部修复，是否优于朴素回测反馈循环？                                                                             
     46 +- RQ2: 引入样本外稳健性与市场 regime 约束后，是否能显著降低过拟合并提升 OOS 表现？                                                      
     47 +- RQ3: 能力自适应动作空间，是否能更好利用强 coding model，同时抑制弱模型失控？                                                          
     48 +                                                                                                                                        
     49 +5. 三条技术主线                                                                                                                         
     50 +                                                                                                                                        
     51 +A. Diagnostic-Driven Block Repair                                                                                                       
     52 +- 回测器输出结构化诊断                                                                                                                  
     53 +- 诊断结果指出问题类型、证据、影响 block、建议动作                                                                                      
     54 +- 模型先输出 repair plan，再只修改被命中的 block                                                                                        
     55 +                                                                                                                                        
     56 +B. Robustness-Aware Verifier                                                                                                            
     57 +- 默认使用 walk-forward 验证                                                                                                            
     58 +- 默认输出不同市场 regime 的分桶表现                                                                                                    
     59 +- 选优目标从收益最大化改为稳健性综合得分                                                                                                
     60 +                                                                                                                                        
     61 +C. Capability-Adaptive Action Policy                                                                                                    
     62 +- 为不同模型定义能力档位                                                                                                                
     63 +- 为不同能力档位分配不同编辑权限                                                                                                        
     64 +- 将模型能力、失败类型、预算约束纳入动作路由                                                                                            
     65 +                                                                                                                                        
     66 +6. 目标系统架构                                                                                                                         
     67 +                                                                                                                                        
     68 +自然语言需求 / 既有策略                                                                                                                 
     69 +-> 模板与安全检查                                                                                                                       
     70 +-> 初始代码生成                                                                                                                         
     71 +-> 回测 + Walk-forward 验证                                                                                                             
     72 +-> 结构化诊断报告                                                                                                                       
     73 +-> 修复计划生成(JSON)                                                                                                                   
     74 +-> 目标 block patch                                                                                                                     
     75 +-> 安全与静态校验                                                                                                                       
     76 +-> 再回测与稳健性评分                                                                                                                   
     77 +-> Pareto Archive 选优                                                                                                                  
     78 +                                                                                                                                        
     79 +7. 需要新增的模块                                                                                                                       
     80 +                                                                                                                                        
     81 +- ai/diagnostics.py                                                                                                                     
     82 +- ai/repair_planner.py                                                                                                                  
     83 +- ai/objectives.py                                                                                                                      
     84 +- ai/action_policy.py                                                                                                                   
     85 +- ai/regime_analysis.py                                                                                                                 
     86 +- tools/run_model_benchmark.py                                                                                                          
     87 +- tools/run_walk_forward_eval.py                                                                                                        
     88 +                                                                                                                                        
     89 +8. 需要改造的已有模块                                                                                                                   
     90 +                                                                                                                                        
     91 +- ai/strategy_generator.py                                                                                                              
     92 +- ai/iteration_engine.py                                                                                                                
     93 +- ai/backtest_executor.py                                                                                                               
     94 +- ai/strategy_security.py                                                                                                               
     95 +- backtest/metrics.py                                                                                                                   
     96 +- backtest/run_result.py                                                                                                                
     97 +- core/run_metadata.py                                                                                                                  
     98 +- config/config.ini                                                                                                                     
     99 +                                                                                                                                        
    100 +9. 诊断器设计                                                                                                                           
    101 +                                                                                                                                        
    102 +建议统一数据结构：                                                                                                                      
    103 +                                                                                                                                        
    104 +class DiagnosticIssue:                                                                                                                  
    105 +    issue_type: str                                                                                                                     
    106 +    severity: float                                                                                                                     
    107 +    target_blocks: list[str]                                                                                                            
    108 +    evidence: dict                                                                                                                      
    109 +    suggested_actions: list[str]                                                                                                        
    110 +                                                                                                                                        
    111 +class DiagnosticReport:                                                                                                                 
    112 +    executable: bool                                                                                                                    
    113 +    constraints_met: bool                                                                                                               
    114 +    in_sample_metrics: dict                                                                                                             
    115 +    oos_metrics: dict                                                                                                                   
    116 +    regime_metrics: dict                                                                                                                
    117 +    issues: list[DiagnosticIssue]                                                                                                       
    118 +                                                                                                                                        
    119 +首批问题类型：                                                                                                                          
    120 +- too_few_trades                                                                                                                        
    121 +- overtrading                                                                                                                           
    122 +- high_drawdown                                                                                                                         
    123 +- low_win_rate                                                                                                                          
    124 +- poor_oos_generalization                                                                                                               
    125 +- regime_instability                                                                                                                    
    126 +- signal_concentration                                                                                                                  
    127 +- timing_overfilter                                                                                                                     
    128 +- factor_redundancy                                                                                                                     
    129 +- constraint_violation                                                                                                                  
    130 +                                                                                                                                        
    131 +10. 修复计划生成                                                                                                                        
    132 +                                                                                                                                        
    133 +repair plan 示例：                                                                                                                      
    134 +{                                                                                                                                       
    135 +  "actions": [                                                                                                                          
    136 +    {                                                                                                                                   
    137 +      "block_id": "conditions",                                                                                                         
    138 +      "op": "loosen_entry_threshold",                                                                                                   
    139 +      "reason": "too_few_trades + timing_overfilter",                                                                                   
    140 +      "constraints": {                                                                                                                  
    141 +        "keep_no_future_data": true,                                                                                                    
    142 +        "keep_vectorized": true,                                                                                                        
    143 +        "max_new_lines": 12                                                                                                             
    144 +      }                                                                                                                                 
    145 +    }                                                                                                                                   
    146 +  ]                                                                                                                                     
    147 +}                                                                                                                                       
    148 +                                                                                                                                        
    149 +原则：                                                                                                                                  
    150 +- planner 只负责改什么                                                                                                                  
    151 +- generator 只负责怎么改                                                                                                                
    152 +- patch 只允许触碰被命中的 block                                                                                                        
    153 +                                                                                                                                        
    154 +11. 生成器与迭代引擎改造                                                                                                                
    155 +                                                                                                                                        
    156 +strategy_generator.py:                                                                                                                  
    157 +- 从直接生成代码改为两阶段：generate_plan(...) + apply_plan_and_patch(...)                                                              
    158 +- 默认修复阶段优先 targeted_patch                                                                                                       
    159 +- 只有强模型在连续无提升时才允许 full_rewrite                                                                                           
    160 +                                                                                                                                        
    161 +iteration_engine.py:                                                                                                                    
    162 +- 保存 diagnostic_report 和 repair_plan                                                                                                 
    163 +- 按 robust_score 排序，而不是单一收益                                                                                                  
    164 +- 引入 Pareto archive                                                                                                                   
    165 +- 至少保留 return_best、drawdown_best、robust_best、trade_quality_best                                                                  
    166 +                                                                                                                                        
    167 +12. 稳健性验证协议                                                                                                                      
    168 +                                                                                                                                        
    169 +walk-forward:                                                                                                                           
    170 +- 4 个 fold                                                                                                                             
    171 +- 每个 fold 采用 train / validation / test                                                                                              
    172 +- 报告 fold 级和整体聚合指标                                                                                                            
    173 +                                                                                                                                        
    174 +regime 分析：                                                                                                                           
    175 +- 上涨趋势                                                                                                                              
    176 +- 下跌趋势                                                                                                                              
    177 +- 高波动震荡                                                                                                                            
    178 +- 低波动震荡                                                                                                                            
    179 +                                                                                                                                        
    180 +robust_score:                                                                                                                           
    181 +0.30 * normalized_oos_calmar                                                                                                            
    182 ++ 0.25 * normalized_oos_sharpe                                                                                                          
    183 ++ 0.20 * normalized_oos_cum_return                                                                                                      
    184 +- 0.15 * normalized_max_drawdown                                                                                                        
    185 +- 0.05 * normalized_regime_dispersion                                                                                                   
    186 +- 0.05 * normalized_turnover                                                                                                            
    187 +                                                                                                                                        
    188 +并加入 oos_gap_penalty 作为过拟合惩罚                                                                                                   
    189 +                                                                                                                                        
    190 +13. 模型能力自适应策略                                                                                                                  
    191 +                                                                                                                                        
    192 +建议能力映射：                                                                                                                          
    193 +- qwen3-max = medium                                                                                                                    
    194 +- claude-sonnet-4-20250514 = strong                                                                                                     
    195 +- codex-* = strong                                                                                                                      
    196 +- gpt-4o-mini = medium                                                                                                                  
    197 +                                                                                                                                        
    198 +动作空间：                                                                                                                              
    199 +- slot_fill                                                                                                                             
    200 +- single_block_edit                                                                                                                     
    201 +- multi_block_edit                                                                                                                      
    202 +- full_rewrite                                                                                                                          
    203 +                                                                                                                                        
    204 +路由规则：                                                                                                                              
    205 +- 第 1 轮允许较大动作空间
    206 +- 第 2 到 4 轮优先 targeted_patch                                                                                                       
    207 +- 连续 2 轮无提升：强模型允许 full_rewrite                                                                                              
    208 +- 弱模型永不允许 full_rewrite                                                                                                           
    209 +                                                                                                                                        
    210 +14. Benchmark 与实验协议                                                                                                                
    211 +                                                                                                                                        
    212 +任务集：                                                                                                                                
    213 +- 至少 20 个任务                                                                                                                        
    214 +- 趋势、反转、波动收缩突破、低回撤、高胜率短持有 5 类                                                                                   
    215 +                                                                                                                                        
    216 +baseline：                                                                                                                              
    217 +- Zero-shot                                                                                                                             
    218 +- Current naive loop                                                                                                                    
    219 +- Random block perturbation                                                                                                             
    220 +- Human-written baseline                                                                                                                
    221 +- Strong model direct full rewrite                                                                                                      
    222 +                                                                                                                                        
    223 +ablation：                                                                                                                              
    224 +- 去掉诊断器                                                                                                                            
    225 +- 去掉 walk-forward verifier                                                                                                            
    226 +- 去掉能力自适应动作策略                                                                                                                
    227 +- 去掉 targeted patch，仅保留 full rewrite                                                                                              
    228 +                                                                                                                                        
    229 +统计：                                                                                                                                  
    230 +- task-level mean / median                                                                                                              
    231 +- bootstrap 95% CI                                                                                                                      
    232 +- Wilcoxon signed-rank                                                                                                                  
    233 +- effect size                                                                                                                           
    234 +                                                                                                                                        
    235 +15. 复现要求                                                                                                                            
    236 +                                                                                                                                        
    237 +- 固定任务集和实验配置                                                                                                                  
    238 +- 固定模型参数、温度和动作空间                                                                                                          
    239 +- 每次 run 记录完整 metadata                                                                                                            
    240 +- 所有汇总结果可由原始 run metadata 自动重建                                                                                            
    241 +- 提供最小可运行数据集或离线 mock 方案                                                                                                  
    242 +- 提供开源版本的 smoke test 和 benchmark test                                                                                           
    243 +                                                                                                                                        
    244 +建议新增工具：                                                                                                                          
    245 +- tools/export_experiment_manifest.py                                                                                                   
    246 +- tools/build_repro_bundle.py                                                                                                           
    247 +                                                                                                                                        
    248 +16. 分阶段实施计划                                                                                                                      
    249 +                                                                                                                                        
    250 +Phase 0: 冻结当前基线                                                                                                                   
    251 +- 固化 naive loop                                                                                                                       
    252 +- 整理 qwen / codex / claude 可复现实验入口                                                                                             
    253 +- 建立统一 run metadata 导出协议                                                                                                        
    254 +                                                                                                                                        
    255 +Phase 1: 诊断器与元数据扩展                                                                                                             
    256 +- 新增 ai/diagnostics.py                                                                                                                
    257 +- 扩展 trade-level 和 regime-level 统计                                                                                                 
    258 +- 将诊断结果写入 run_meta                                                                                                               
    259 +                                                                                                                                        
    260 +Phase 2: Planner + Targeted Patch                                                                                                       
    261 +- 新增 ai/repair_planner.py                                                                                                             
    262 +- 重构 ai/strategy_generator.py                                                                                                         
    263 +- patch 后再次执行 strategy_security 和静态结构校验                                                                                     
    264 +                                                                                                                                        
    265 +Phase 3: Walk-forward 与稳健性目标                                                                                                      
    266 +- 新增 ai/objectives.py                                                                                                                 
    267 +- 新增 ai/regime_analysis.py                                                                                                            
    268 +- 在 ai/backtest_executor.py 中支持 fold 评估                                                                                           
    269 +- 在 ai/iteration_engine.py 中按 robust_score 排序                                                                                      
    270 +                                                                                                                                        
    271 +Phase 4: 模型能力自适应动作策略                                                                                                         
    272 +- 新增 ai/action_policy.py                                                                                                              
    273 +- 配置模型能力映射                                                                                                                      
    274 +- 将动作路由纳入迭代引擎                                                                                                                
    275 +                                                                                                                                        
    276 +Phase 5: 标准任务集与全量实验                                                                                                           
    277 +- 整理 20 个标准化任务                                                                                                                  
    278 +- 跑 3 类模型、5 类 baseline、4 类 ablation                                                                                             
    279 +- 生成自动汇总报告和显著性分析                                                                                                          
    280 +                                                                                                                                        
    281 +Phase 6: 开源与投稿准备                                                                                                                 
    282 +- 清理开源版配置与密钥依赖                                                                                                              
    283 +- 提供最小运行说明                                                                                                                      
    284 +- 输出论文图表、实验协议、附录材料                                                                                                      
    285 +                                                                                                                                        
    286 +17. 12 周时间表                                                                                                                         
    287 +                                                                                                                                        
    288 +- 第 1-2 周：冻结 baseline，扩展 run metadata，完成 diagnostics 初版                                                                    
    289 +- 第 3-4 周：实现 planner、targeted patch，并接入 iteration engine                                                                      
    290 +- 第 5-7 周：接入 walk-forward、regime 分析、robust_score                                                                               
    291 +- 第 8 周：实现 capability-adaptive action policy                                                                                       
    292 +- 第 9-10 周：跑全量 benchmark，整理 task-level 统计和 ablation                                                                         
    293 +- 第 11 周：完成 failure analysis 与显著性检验                                                                                          
    294 +- 第 12 周：生成开源复现包，写论文初稿                                                                                                  
    295 +                                                                                                                                        
    296 +18. 成功标准                                                                                                                            
    297 +                                                                                                                                        
    298 +- 相比当前 naive loop，OOS robust_score 在任务集上稳定提升                                                                              
    299 +- 诊断驱动 patch 的成功率显著高于直接重写                                                                                               
    300 +- 强模型在受约束编辑任务中显著优于弱模型，并有统计支持                                                                                  
    301 +- walk-forward 结果稳定，不依赖单一时间窗口                                                                                             
    302 +- 所有结论均可从原始 run metadata 重建                                                                                                  
    303 +- 有充分 failure analysis，能解释系统何时成功、何时失败                                                                                 
    304 +                                                                                                                                        
    305 +19. 风险与应对                                                                                                                          
    306 +                                                                                                                                        
    307 +风险 1：诊断器信息不足                                                                                                                  
    308 +- 优先补 trade-level、signal-level、regime-level 统计                                                                                   
    309 +- 第一阶段先用规则诊断                                                                                                                  
    310 +                                                                                                                                        
    311 +风险 2：targeted patch 仍然无效                                                                                                         
    312 +- 保留强模型 full_rewrite 兜底                                                                                                          
    313 +- 将 planner 与 generator 分离                                                                                                          
    314 +                                                                                                                                        
    315 +风险 3：walk-forward 成本过高                                                                                                           
    316 +- 初期先压缩任务集和 fold 长度                                                                                                          
    317 +- 对候选先做单段粗筛，再做 walk-forward 精筛                                                                                            
    318 +                                                                                                                                        
    319 +风险 4：Claude 本地证据不足                                                                                                             
    320 +- benchmark 前补齐 Claude 运行记录                                                                                                      
    321 +- 所有结论以本地实验为准                                                                                                                
    322 +                                                                                                                                        
    323 +20. 最终建议                                                                                                                            
    324 +                                                                                                                                        
    325 +项目若要冲 1 区，不应继续围绕“旧自动基线能否靠多轮 prompt 迭代越变越好”展开，而应升级为：                                               
    326 +                                                                                                                                        
    327 +诊断驱动的受约束策略修复系统 + 样本外稳健性验证器 + 强模型能力自适应动作路由