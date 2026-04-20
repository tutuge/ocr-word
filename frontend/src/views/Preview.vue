<script lang="ts" setup>
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NSpace, useMessage, NSpin } from 'naive-ui'
import { exportDocxWithDialog, initApiBase } from '../api'

const router = useRouter()
const message = useMessage()
const loading = ref(false)

interface Point { x: number; y: number }
interface NodeBox {
  id: string
  rect: { Min: Point; Max: Point }
  text: string
}
interface Edge {
  from: string
  to: string
  label: string
  arrow: number
  line: { start: Point; end: Point }
}
interface GraphData {
  nodes: NodeBox[]
  edges: Edge[]
  img_size: Point
}

const graph = ref<GraphData | null>(null)
const previewB64 = ref('')

const svgViewBox = computed(() => {
  if (!graph.value) return '0 0 800 600'
  return `0 0 ${graph.value.img_size.x} ${graph.value.img_size.y}`
})

onMounted(async () => {
  await initApiBase()
  const raw = sessionStorage.getItem('recognizeResult')
  if (!raw) {
    message.warning('没有识别结果，请先上传图片')
    router.push('/upload')
    return
  }
  const data = JSON.parse(raw)
  graph.value = data.graph
  previewB64.value = data.preview_b64
})

async function handleExport() {
  if (!graph.value) return
  loading.value = true
  try {
    await exportDocxWithDialog(graph.value)
    message.success('Word 文件已保存')
  } catch (e: unknown) {
    const err = e as Error
    message.error('导出失败: ' + err.message)
  } finally {
    loading.value = false
  }
}

function goBack() {
  router.push('/upload')
}

function getNodeById(id: string): NodeBox | undefined {
  return graph.value?.nodes.find(n => n.id === id)
}
</script>

<template>
  <div class="preview-page">
    <header class="toolbar">
      <NSpace>
        <NButton @click="goBack">返回上传</NButton>
        <NButton type="primary" :loading="loading" @click="handleExport">
          导出 Word
        </NButton>
      </NSpace>
    </header>

    <div class="content">
      <div class="panel">
        <h3 class="panel-title">原图 + 检测结果</h3>
        <div class="panel-body">
          <img v-if="previewB64" :src="'data:image/png;base64,' + previewB64" class="preview-img" />
          <p v-else class="no-data">暂无预览</p>
        </div>
      </div>

      <div class="panel">
        <h3 class="panel-title">结构预览</h3>
        <div class="panel-body">
          <svg v-if="graph" :viewBox="svgViewBox" class="structure-svg" preserveAspectRatio="xMidYMid meet">
            <defs>
              <marker id="arrowhead" markerWidth="10" markerHeight="7" refX="10" refY="3.5" orient="auto">
                <polygon points="0 0, 10 3.5, 0 7" fill="#333" />
              </marker>
            </defs>

            <!-- 先连线后文本框：与 Word 中「连线在下、文本框在上」一致 -->
            <g v-for="edge in graph.edges" :key="`e-${edge.from}-${edge.to}-line`">
              <line
                :x1="edge.line.start.x" :y1="edge.line.start.y"
                :x2="edge.line.end.x" :y2="edge.line.end.y"
                stroke="#666" stroke-width="2"
                :marker-end="edge.arrow === 1 || edge.arrow === 3 ? 'url(#arrowhead)' : ''"
                :marker-start="edge.arrow === 2 || edge.arrow === 3 ? 'url(#arrowhead)' : ''"
              />
            </g>

            <g v-for="node in graph.nodes" :key="node.id">
              <rect
                :x="node.rect.Min.x" :y="node.rect.Min.y"
                :width="node.rect.Max.x - node.rect.Min.x"
                :height="node.rect.Max.y - node.rect.Min.y"
                fill="white" stroke="#333" stroke-width="2"
              />
              <text
                :x="(node.rect.Min.x + node.rect.Max.x) / 2"
                :y="(node.rect.Min.y + node.rect.Max.y) / 2"
                font-size="12" fill="#333" text-anchor="middle"
                dominant-baseline="central"
              >{{ node.text }}</text>
            </g>

            <g v-for="edge in graph.edges" :key="`e-${edge.from}-${edge.to}-lbl`">
              <text
                v-if="edge.label"
                :x="(edge.line.start.x + edge.line.end.x) / 2"
                :y="(edge.line.start.y + edge.line.end.y) / 2 - 5"
                font-size="12" fill="#e74c3c" text-anchor="middle"
              >{{ edge.label }}</text>
            </g>
          </svg>
          <p v-else class="no-data">暂无结构数据</p>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.preview-page {
  width: 100%;
  height: 100vh;
  display: flex;
  flex-direction: column;
  background: #f0f2f5;
}

.toolbar {
  padding: 12px 24px;
  background: white;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
  z-index: 10;
}

.content {
  flex: 1;
  display: flex;
  gap: 16px;
  padding: 16px;
  overflow: hidden;
}

.panel {
  flex: 1;
  background: white;
  border-radius: 12px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.05);
}

.panel-title {
  padding: 12px 16px;
  border-bottom: 1px solid #eee;
  font-size: 15px;
  font-weight: 600;
  color: #333;
}

.panel-body {
  flex: 1;
  padding: 16px;
  overflow: auto;
  display: flex;
  align-items: center;
  justify-content: center;
}

.preview-img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: 8px;
}

.structure-svg {
  width: 100%;
  height: 100%;
}

.no-data {
  color: #aaa;
  font-size: 14px;
}
</style>
