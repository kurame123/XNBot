<template>
  <div>
    <div class="page-title">配置编辑</div>

    <div class="config-tabs">
      <button
        v-for="name in configNames"
        :key="name"
        class="config-tab"
        :class="{ active: activeConfig === name }"
        @click="loadConfig(name)"
      >
        {{ name }}
      </button>
    </div>

    <div class="glass-card config-editor" v-if="activeConfig">
      <div class="editor-header">
        <span class="editor-filename">{{ activeConfig }}_config.toml</span>
        <div class="editor-actions">
          <button class="btn-ghost" @click="loadConfig(activeConfig)">重置</button>
          <button class="btn-primary" :disabled="saving" @click="save">
            {{ saving ? '保存中...' : '保存' }}
          </button>
        </div>
      </div>
      <div class="editor-body" v-if="loading">
        <div class="loading-text">加载中...</div>
      </div>
      <textarea
        v-else
        v-model="content"
        class="code-editor"
        spellcheck="false"
      />
    </div>

    <div class="glass-card empty-hint" v-else-if="!loading">
      <span>← 选择一个配置文件</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useMessage } from 'naive-ui'
import { listConfigs, getConfig, updateConfig } from '@/api'

const configNames = ref<string[]>([])
const activeConfig = ref('')
const content = ref('')
const loading = ref(false)
const saving = ref(false)
const message = useMessage()

async function loadConfig(name: string) {
  activeConfig.value = name
  loading.value = true
  try {
    const res = await getConfig(name)
    content.value = res.data.content
  } catch {
    message.error('加载失败')
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  try {
    await updateConfig(activeConfig.value, content.value)
    message.success('保存成功（重启 bot 后生效）')
  } catch {
    message.error('保存失败')
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  try {
    const res = await listConfigs()
    configNames.value = res.data.configs
    if (configNames.value.length) loadConfig(configNames.value[0]!)
  } catch {
    message.error('获取配置列表失败')
  }
})
</script>

<style scoped>
.config-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.config-tab {
  padding: 7px 18px;
  border-radius: 8px;
  border: 1px solid rgba(74, 158, 255, 0.2);
  background: rgba(255, 255, 255, 0.5);
  color: #5a7a9a;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
  font-family: inherit;
}

.config-tab:hover {
  background: rgba(74, 158, 255, 0.1);
  color: #2d7dd2;
  border-color: rgba(74, 158, 255, 0.35);
}

.config-tab.active {
  background: linear-gradient(135deg, rgba(74, 158, 255, 0.2), rgba(168, 212, 255, 0.15));
  color: #1a6bc4;
  font-weight: 600;
  border-color: rgba(74, 158, 255, 0.4);
}

.config-editor {
  padding: 0;
  overflow: hidden;
}

.editor-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid rgba(74, 158, 255, 0.1);
  background: rgba(74, 158, 255, 0.04);
}

.editor-filename {
  font-size: 12px;
  color: #7a9ab8;
  font-family: 'Consolas', monospace;
}

.editor-actions {
  display: flex;
  gap: 8px;
}

.btn-ghost {
  padding: 5px 14px;
  border-radius: 6px;
  border: 1px solid rgba(74, 158, 255, 0.25);
  background: transparent;
  color: #5a7a9a;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
  font-family: inherit;
}

.btn-ghost:hover {
  background: rgba(74, 158, 255, 0.08);
  color: #2d7dd2;
}

.btn-primary {
  padding: 5px 14px;
  border-radius: 6px;
  border: none;
  background: linear-gradient(135deg, #4a9eff, #2d7dd2);
  color: white;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
  font-family: inherit;
}

.btn-primary:hover {
  background: linear-gradient(135deg, #6db3ff, #4a9eff);
  box-shadow: 0 2px 8px rgba(74, 158, 255, 0.35);
}

.btn-primary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.editor-body {
  padding: 24px;
}

.loading-text {
  color: #7a9ab8;
  font-size: 14px;
}

.code-editor {
  width: 100%;
  min-height: 520px;
  padding: 16px;
  background: rgba(248, 252, 255, 0.8);
  border: none;
  outline: none;
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: 13px;
  line-height: 1.7;
  color: #2a4a6a;
  resize: vertical;
  display: block;
}

.empty-hint {
  padding: 60px;
  text-align: center;
  color: #7a9ab8;
  font-size: 14px;
}
</style>
