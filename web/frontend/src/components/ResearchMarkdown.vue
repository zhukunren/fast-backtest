<script lang="ts">
import { defineComponent, h, type VNodeChild } from 'vue'

/** Render a small Markdown subset as Vue nodes. Raw HTML is always plain text. */
export default defineComponent({
  props: { text: { type: String, required: true }, evidenceEnabled: { type: Boolean, default: true } },
  emits: { locate: (_target: { kind: 'date' | 'stock'; value: string }) => true },
  setup(props, { emit }) {
    function inline(text: string, depth = 0): VNodeChild[] {
      if (depth > 3) return [text]
      const tokens =
        /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\([^\s)]+\)|\b\d{4}-\d{2}-\d{2}\b|\b\d{6}\.(?:SZ|SH|BJ)\b)/g
      const nodes: VNodeChild[] = []
      let position = 0
      for (const match of text.matchAll(tokens)) {
        nodes.push(text.slice(position, match.index))
        const token = match[0]
        if (token.startsWith('**')) nodes.push(h('strong', inline(token.slice(2, -2), depth + 1)))
        else if (token.startsWith('`')) nodes.push(h('code', token.slice(1, -1)))
        else if (token.startsWith('[')) {
          const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token)!
          const safe = /^(https?:\/\/|\/(?![/\\])|#)/i.test(link[2]!)
          nodes.push(safe ? h('a', { href: link[2], target: '_blank', rel: 'noopener noreferrer' }, link[1]) : link[1])
        } else {
          if (!props.evidenceEnabled) {
            nodes.push(token)
            position = match.index! + token.length
            continue
          }
          const kind = token.includes('.') ? 'stock' : 'date'
          nodes.push(
            h(
              'button',
              {
                type: 'button',
                class: 'research-evidence-link',
                title: kind === 'date' ? '在净值图定位日期' : '查看个股交易',
                onClick: () => emit('locate', { kind, value: token }),
              },
              token,
            ),
          )
        }
        position = match.index! + token.length
      }
      nodes.push(text.slice(position))
      return nodes
    }
    function cells(line: string) {
      return line
        .trim()
        .replace(/^\||\|$/g, '')
        .split('|')
        .map((cell) => cell.trim())
    }
    return () => {
      const lines = props.text.replace(/\r\n/g, '\n').split('\n')
      const blocks: VNodeChild[] = []
      for (let index = 0; index < lines.length;) {
        const line = lines[index]!
        if (!line.trim()) {
          index += 1
          continue
        }
        if (/^\s*```/.test(line)) {
          const code: string[] = []
          index += 1
          while (index < lines.length && !/^\s*```/.test(lines[index]!)) code.push(lines[index++]!)
          if (index < lines.length) index += 1
          blocks.push(h('pre', h('code', code.join('\n'))))
          continue
        }
        if (line.includes('|') && /^\s*\|?\s*:?-{3,}:?\s*\|/.test(lines[index + 1] || '')) {
          const headers = cells(line)
          index += 2
          const rows: string[][] = []
          while (index < lines.length && lines[index]!.includes('|') && lines[index]!.trim())
            rows.push(cells(lines[index++]!))
          blocks.push(
            h('div', { class: 'research-markdown-table', tabindex: 0, role: 'region', 'aria-label': '分析数据表' }, [
              h('table', [
                h(
                  'thead',
                  h(
                    'tr',
                    headers.map((cell) => h('th', { scope: 'col' }, inline(cell))),
                  ),
                ),
                h(
                  'tbody',
                  rows.map((row) =>
                    h(
                      'tr',
                      headers.map((_, column) => h('td', inline(row[column] || ''))),
                    ),
                  ),
                ),
              ]),
            ]),
          )
          continue
        }
        const heading = /^(#{1,4})\s+(.+)$/.exec(line)
        if (heading) {
          blocks.push(h(`h${Math.min(heading[1]!.length + 2, 6)}`, inline(heading[2]!)))
          index += 1
          continue
        }
        const list = /^\s*(?:[-*]|\d+\.)\s+/.exec(line)
        if (list) {
          const ordered = /\d/.test(list[0])
          const pattern = ordered ? /^\s*\d+\.\s+/ : /^\s*[-*]\s+/
          const items: VNodeChild[] = []
          while (index < lines.length && pattern.test(lines[index]!))
            items.push(h('li', inline(lines[index++]!.replace(pattern, ''))))
          blocks.push(h(ordered ? 'ol' : 'ul', items))
          continue
        }
        blocks.push(h('p', inline(line)))
        index += 1
      }
      return h('div', { class: 'research-markdown' }, blocks)
    }
  },
})
</script>

<style>
.research-markdown {
  overflow-wrap: anywhere;
  line-height: 1.8;
}
.research-markdown p {
  margin: 6px 0;
  white-space: pre-wrap;
}
.research-markdown h3,
.research-markdown h4,
.research-markdown h5,
.research-markdown h6 {
  margin: 14px 0 6px;
  font-size: 1em;
}
.research-markdown ul,
.research-markdown ol {
  padding-left: 22px;
}
.research-markdown pre {
  overflow: auto;
  padding: 12px;
  background: var(--ui-surface-subtle);
  border-radius: 6px;
  white-space: pre;
}
.research-markdown-table {
  max-width: 100%;
  overflow-x: auto;
}
.research-markdown table {
  border-collapse: collapse;
  font-size: 13px;
  width: 100%;
}
.research-markdown th,
.research-markdown td {
  padding: 6px 10px;
  border: 1px solid var(--ui-border);
  text-align: left;
}
.research-markdown a,
.research-evidence-link {
  color: var(--ui-primary);
}
.research-evidence-link {
  display: inline;
  border: 0;
  padding: 0 2px;
  background: transparent;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
  font: inherit;
}
</style>
