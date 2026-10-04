;(() => {
  function selectedLabel(value) {
    const names = {
      terminal: '数据终端型',
      research: '研究简报型',
      cockpit: '图表驾驶舱型',
    }
    return names[value] || ''
  }

  function updateChoiceNotice(value) {
    const notice = document.querySelector('[data-choice-notice]')
    if (!notice) return
    const title = notice.querySelector('strong')
    const detail = notice.querySelector('span')
    if (value && selectedLabel(value)) {
      if (title) title.textContent = `已暂定：${selectedLabel(value)}`
      if (detail) detail.textContent = '可继续打开其他方案比对，最终选择不影响现有产品。'
      return
    }
    if (title) title.textContent = '尚未选择视觉方向'
    if (detail) detail.textContent = '每套原型使用相同的策略研究场景，方便直接比较。'
  }

  function persistChoice(value) {
    updateChoiceNotice(value)
  }

  updateChoiceNotice('')

  document.querySelectorAll('[data-choice]').forEach((button) => {
    button.addEventListener('click', () => persistChoice(button.dataset.choice || ''))
  })

  document.querySelectorAll('[data-range]').forEach((button) => {
    button.addEventListener('click', () => {
      const group = button.closest('[data-range-group]')
      if (!group) return
      group.querySelectorAll('[data-range]').forEach((item) => {
        item.setAttribute('aria-pressed', String(item === button))
      })
      const label = document.querySelector('[data-range-copy]')
      if (label) label.textContent = button.dataset.rangeCopy || button.textContent || ''
    })
  })

  document.querySelectorAll('[data-toggle-target]').forEach((button) => {
    button.addEventListener('click', () => {
      const target = document.querySelector(button.dataset.toggleTarget || '')
      if (!target) return
      const opening = target.hasAttribute('hidden')
      target.toggleAttribute('hidden', !opening)
      button.setAttribute('aria-expanded', String(opening))
      button.textContent = opening ? '收起执行细节' : '查看执行细节'
    })
  })

  document.querySelectorAll('[data-active-list]').forEach((list) => {
    list.addEventListener('click', (event) => {
      const button = event.target.closest('button[aria-pressed]')
      if (!button || !list.contains(button)) return
      list.querySelectorAll('button[aria-pressed]').forEach((item) => {
        item.setAttribute('aria-pressed', String(item === button))
      })
    })
  })

  document.querySelectorAll('[data-density-toggle]').forEach((button) => {
    button.addEventListener('click', () => {
      const compact = document.body.classList.toggle('is-dense')
      button.setAttribute('aria-pressed', String(compact))
      button.textContent = compact ? '标准密度' : '紧凑密度'
    })
  })
})()
