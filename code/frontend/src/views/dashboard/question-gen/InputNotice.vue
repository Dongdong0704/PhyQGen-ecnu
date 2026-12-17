<template>
  <div v-if="review.privateInput || review.high || review.medium" class="notices">
    <div v-if="review.privateInput" class="notice blocked" role="alert">
      <el-icon aria-hidden="true"><Lock /></el-icon>
      <div>
        <strong>隐私保护 · 暂停提交</strong>
        <p>命题要求或补充约束中疑似含手机号或身份证号。请删除号码，或在本机替换后检查文本。</p>
        <el-button size="small" native-type="button" @click="$emit('mask')">
          一键隐藏全部号码
        </el-button>
      </div>
    </div>
    <div v-if="review.high" class="notice blocked" role="alert">
      <el-icon aria-hidden="true"><CircleCloseFilled /></el-icon>
      <div>
        <strong>高风险 · {{ review.high.category }} · 已拦截</strong>
        <p>{{ review.high.action }}</p>
      </div>
    </div>
    <div v-else-if="review.medium" class="notice caution" role="status">
      <el-icon aria-hidden="true"><WarningFilled /></el-icon>
      <div>
        <strong>中风险 · 需教师核验</strong>
        <p>请使用虚构的教学情境，核实数据和实验条件。生成内容仅供课堂分析，请勿据此做现实决策。</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { CircleCloseFilled, Lock, WarningFilled } from '@element-plus/icons-vue'
import type { screenInput } from './screening'

defineProps<{ review: ReturnType<typeof screenInput> }>()
defineEmits<{ mask: [] }>()
</script>

<style scoped>
.notices {
  display: grid;
  gap: 8px;
  margin-bottom: 18px;
}
.notice {
  display: flex;
  gap: 10px;
  padding: 12px 14px;
  border-left: 4px solid currentColor;
  border-radius: 8px;
  line-height: 1.65;
}
.notice .el-icon {
  margin-top: 3px;
  font-size: 18px;
}
.blocked {
  background: #fff1f0;
  color: #9e2331;
}
.caution {
  background: #fff7e6;
  color: #844700;
}
.el-button {
  margin-top: 8px;
}
</style>
