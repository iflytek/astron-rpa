<script setup lang="ts">
import { NiceModal } from '@rpa/components'
import { Tooltip } from 'ant-design-vue'
import { storeToRefs } from 'pinia'

import { SettingCenterModal } from '@/components/SettingCenterModal'
import { utilsManager } from '@/platform'
import { useAppConfigStore } from '@/stores/useAppConfig'
import { usePermissionStore } from '@/stores/usePermissionStore'
import useUserSettingStore from '@/stores/useUserSetting.ts'
import { useUserStore } from '@/stores/useUserStore'

import MessageTip from '../MesssageTip/Index.vue'

import ControlButton from './ControlButton.vue'
import Help from './Help.vue'
import Updater from './Updater.vue'
import UserInfo from './UserInfo.vue'

interface HeaderControlProps {
  setting?: boolean
  control?: boolean
  message?: boolean
  userInfo?: boolean
}

// 控制按钮显示
const props = withDefaults(defineProps<HeaderControlProps>(), ({
  setting: true,
  control: true,
  message: true,
  userInfo: true,
}))

useUserSettingStore()

const appStore = useAppConfigStore()
const userStore = useUserStore()
const permissionStore = usePermissionStore()
const { appInfo } = storeToRefs(appStore)

function handleOpenSetting() {
  NiceModal.show(SettingCenterModal)
}

function handleToControl() {
  utilsManager.openInBrowser(`${appInfo.value.remotePath}admin/`)
}
</script>

<template>
  <Updater />

  <Help />

  <Tooltip v-if="props.setting" :title="$t('setting')">
    <ControlButton @click="handleOpenSetting">
      <rpa-icon name="setting" />
    </ControlButton>
  </Tooltip>

  <Tooltip v-if="props.control && appInfo.appAuthType !== 'casdoor' && userStore.currentTenant?.tenantType !== 'personal' && permissionStore.can('console', 'all')" :title="$t('excellenceCenter')">
    <ControlButton @click="handleToControl">
      <rpa-icon name="desktop" />
    </ControlButton>
  </Tooltip>
  <ControlButton v-if="props.message">
    <MessageTip />
  </ControlButton>
  <ControlButton v-if="props.userInfo">
    <UserInfo />
  </ControlButton>
</template>
