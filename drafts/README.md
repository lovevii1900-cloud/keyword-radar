# 草稿生成 (Draft Generation) — SEO Phase 2

## 工作流

```
雷达发现高分词 → generate_tasks.py 建 "新词建页" 任务
    → generate_draft.py 生成 HTML 草稿 → drafts/<slug>.html
    → Muse 按审稿标准代审 → 通过则 scripts/publish_draft.py 自动发布到 modelpixlab.com
```

**现行规则（2026-10-20 用户授权，取代旧铁律）：用户把审稿权交给了 Muse。
审稿标准：(1)英文无拼写语法错误；(2)不编造事实——价格/规格/日期等关键断言必须可核验，
无法核验的不发布；(3)格式与现有页面一致（模板 header/footer、FAQPage+BreadcrumbList schema、内链有效）。
通过的由 `scripts/publish_draft.py` 经 GitHub Contents API 推送到 lovevii1900-cloud/modelpixlab
（含 sitemap 更新与 live URL 验活），Cloudflare Pages 自动部署。不通过的标记 rejected 并记原因，
不发布。旧铁律"AI 只起草、用户批准后才发布"已废止。

## 运行

```bash
# 自动模式：从 data.json + Wikipedia/HuggingFace 自动研究组装
python3 scripts/generate_draft.py

# 简报模式：Agent 写好内容节，脚本套模板
python3 scripts/generate_draft.py --brief brief.json
```

- 每次最多 2 个草稿（质量优先）
- 只处理 `type=new_page` 且 `status=pending/in_progress`、未关闭、未起草过的任务

## 简报格式 (brief.json)

```json
{
  "flux-3-image-klein": {
    "intro": "段落：X 是什么（只写核验过的事实）",
    "features": [["标题", "描述（可含 HTML 链接）"]],
    "steps": [["步骤标题", "描述"]],
    "faqs": [["问题", "答案（可含 HTML）"]],
    "pricing_note": "定价说明（可选，未核验则省略整个字段）",
    "verdict": "结尾判断句"
  }
}
```

## 状态流转 (drafts/index.json)

`pending_review` → `published`（或 `rejected`）

- `generate_draft.py` 只创建 `pending_review`
- 2026-10-20 起用户授权 Muse 代审：按质量规则逐一审稿，通过的执行
  `scripts/publish_draft.py --slug <slug>` 发布（推送到 lovevii1900-cloud/modelpixlab，
  更新 sitemap 并验活 live URL），状态改为 `published`，填 `published_url`；
  不通过的改为 `rejected` 并记录原因
- 每日发布结果记入 `~/workspace/goals/website-seo-improvement/hidden_files/draft-publish-log.md`

## 质量规则

1. **英文内容**（网站纯英文）
2. **不编造**：pricing/specs/dates 未核验就省略，不写"据报道"式模糊话
3. 模板严格匹配现有页面：inline CSS、header/footer、FAQ `<details>` 结构
4. 每个草稿必含 FAQPage + BreadcrumbList JSON-LD
5. 内链指向现有页面（generator/pricing/how-to-use）
6. CTA 统一导向 `/gpt-image-2-5-generator/`

## 页面类型

当前实现：`What is X` 内容页（新 AI 模型/工具类关键词）。
后续可扩展：vs 对比页、教程页。
