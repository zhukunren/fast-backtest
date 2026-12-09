import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { readLocalState, writeLocalState } from '../../utils/localState'

const STORAGE_KEY = 'jshs.catalog-preview-layout.v1'
const MIN_WIDTH = 280
const MAX_WIDTH = 440

export function useCatalogPreviewLayout(
  container: Ref<HTMLElement | null>,
  inline: Ref<boolean>,
  indexView: Ref<boolean>,
) {
  const saved = readLocalState<{ width?: unknown; collapsed?: unknown } | null>(STORAGE_KEY, null)
  const width = ref(
    typeof saved?.width === 'number' && Number.isFinite(saved.width)
      ? Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, saved.width))
      : 340,
  )
  const collapsed = ref(saved?.collapsed !== false)
  const containerWidth = ref(0)
  const maxWidth = computed(() =>
    containerWidth.value ? Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, containerWidth.value - 536)) : MAX_WIDTH,
  )
  const effectiveWidth = computed(() => Math.min(width.value, maxWidth.value))
  const visible = computed(() => indexView.value && !inline.value && !collapsed.value)
  let observer: ResizeObserver | undefined
  let drag: { id: number; x: number; width: number; cursor: string; selection: string } | null = null

  function persist() {
    writeLocalState(STORAGE_KEY, { width: width.value, collapsed: collapsed.value })
  }
  function stopResize() {
    if (!drag) return
    document.body.style.cursor = drag.cursor
    document.body.style.userSelect = drag.selection
    drag = null
    window.removeEventListener('pointermove', moveResize)
    window.removeEventListener('pointerup', endResize)
    window.removeEventListener('pointercancel', endResize)
    window.removeEventListener('blur', stopResize)
    persist()
  }
  function moveResize(event: PointerEvent) {
    if (!drag || event.pointerId !== drag.id) return
    width.value = Math.round(Math.max(MIN_WIDTH, Math.min(maxWidth.value, drag.width + drag.x - event.clientX)))
  }
  function endResize(event: PointerEvent) {
    if (event.pointerId === drag?.id) stopResize()
  }
  function startResize(event: PointerEvent) {
    if (event.button !== 0 || !visible.value) return
    stopResize()
    event.preventDefault()
    ;(event.currentTarget as HTMLElement).focus({ preventScroll: true })
    drag = {
      id: event.pointerId,
      x: event.clientX,
      width: effectiveWidth.value,
      cursor: document.body.style.cursor,
      selection: document.body.style.userSelect,
    }
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    window.addEventListener('pointermove', moveResize)
    window.addEventListener('pointerup', endResize)
    window.addEventListener('pointercancel', endResize)
    window.addEventListener('blur', stopResize)
  }
  function resizeKeydown(event: KeyboardEvent) {
    const next = {
      ArrowLeft: effectiveWidth.value + 20,
      ArrowRight: effectiveWidth.value - 20,
      Home: MIN_WIDTH,
      End: maxWidth.value,
    }[event.key]
    if (next === undefined) return
    event.preventDefault()
    width.value = Math.max(MIN_WIDTH, Math.min(maxWidth.value, next))
    persist()
  }
  function show() {
    collapsed.value = false
  }
  function toggle() {
    collapsed.value = !collapsed.value
  }
  watch(collapsed, persist)
  watch(visible, (value) => {
    if (!value) stopResize()
  })
  onMounted(() => {
    if (!container.value) return
    const measure = () => {
      containerWidth.value = container.value?.getBoundingClientRect().width || 0
    }
    observer = new ResizeObserver(measure)
    observer.observe(container.value)
    measure()
  })
  onBeforeUnmount(() => {
    stopResize()
    observer?.disconnect()
  })
  return { container, visible, effectiveWidth, maxWidth, minWidth: MIN_WIDTH, show, toggle, startResize, resizeKeydown }
}
