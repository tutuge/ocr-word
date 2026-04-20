<script lang="ts" setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { NUpload, NUploadDragger, NIcon, NButton, NSpin, NSpace, NText, useMessage } from 'naive-ui'
import { recognize, initApiBase } from '../api'

const router = useRouter()
const message = useMessage()
const loading = ref(false)
const previewUrl = ref('')

interface RecognizeResponse {
  code: number
  message: string
  data?: unknown
}

onMounted(async () => {
  await initApiBase()
})

async function handleUpload({ file }: { file: { file: File } }) {
  if (!file.file) return
  loading.value = true
  previewUrl.value = URL.createObjectURL(file.file)

  try {
    const result = (await recognize(file.file)) as RecognizeResponse
    if (result.code !== 0) {
      message.error(result.message || '识别失败')
      return
    }
    if (result.data === undefined) {
      message.error('无识别数据')
      return
    }

    sessionStorage.setItem('recognizeResult', JSON.stringify(result.data))
    router.push('/preview')
  } catch (e: any) {
    message.error('识别请求失败: ' + e.message)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="upload-page">
    <div class="upload-card">
      <h1 class="title">图片识别转 Word</h1>
      <p class="subtitle">上传组织架构图，自动识别并生成可编辑的 Word 文档</p>

      <NSpin :show="loading" description="正在识别中...">
        <NUpload
          :max="1"
          accept="image/*"
          :show-file-list="false"
          :custom-request="handleUpload as any"
        >
          <NUploadDragger>
            <div class="dragger-content">
              <div class="dragger-icon">📄</div>
              <NText class="dragger-text">点击或拖拽图片到此区域上传</NText>
              <NText depth="3" class="dragger-hint">支持 PNG、JPG、BMP 等格式</NText>
            </div>
          </NUploadDragger>
        </NUpload>
      </NSpin>

      <div v-if="previewUrl" class="preview-thumb">
        <img :src="previewUrl" alt="preview" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.upload-page {
  width: 100%;
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
}

.upload-card {
  background: white;
  border-radius: 16px;
  padding: 48px;
  width: 560px;
  max-width: 90vw;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.15);
}

.title {
  font-size: 28px;
  font-weight: 700;
  text-align: center;
  color: #1a1a2e;
  margin-bottom: 8px;
}

.subtitle {
  text-align: center;
  color: #888;
  margin-bottom: 32px;
  font-size: 14px;
}

.dragger-content {
  padding: 40px 20px;
  text-align: center;
}

.dragger-icon {
  font-size: 48px;
  margin-bottom: 16px;
}

.dragger-text {
  display: block;
  font-size: 16px;
  margin-bottom: 8px;
}

.dragger-hint {
  display: block;
  font-size: 12px;
}

.preview-thumb {
  margin-top: 24px;
  text-align: center;
}

.preview-thumb img {
  max-width: 100%;
  max-height: 200px;
  border-radius: 8px;
  border: 1px solid #eee;
}
</style>
