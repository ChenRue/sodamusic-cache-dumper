<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { PhArrowsClockwise } from "@phosphor-icons/vue";
import { usePreflight } from "@/composables/usePreflight";
import { useSources } from "@/composables/useSources";
import { useTargetSearch } from "@/composables/useTargetSearch";
import { useJob } from "@/composables/useJob";
import { useExportConfig } from "@/stores/exportConfig";
import { DEFAULT_MP3_BITRATE } from "@/lib/constants";
import {
  openPath,
  startExport,
  startTargetJob,
  type ExportPayload,
  type TargetPayload,
} from "@/lib/api";
import Button from "@/components/ui/Button.vue";
import Badge from "@/components/ui/Badge.vue";
import StatusCard from "@/components/sections/StatusCard.vue";
import ActionCenter from "@/components/sections/ActionCenter.vue";
import ExportConfigBar from "@/components/sections/ExportConfigBar.vue";
import JobProgress from "@/components/sections/JobProgress.vue";
import SettingsPanel from "@/components/sections/SettingsPanel.vue";
import SourceList from "@/components/sections/SourceList.vue";
import TargetSearch from "@/components/sections/TargetSearch.vue";

const config = useExportConfig();
const preflight = usePreflight(6000);
const sources = useSources();
const targetSearch = useTargetSearch();
const job = useJob(1200);

const showTarget = ref(false);
const targetQuery = ref("");
const targetArtist = ref("");
const targetVersion = ref("lossless/flac");
const targetTimeout = ref(0);

const runtime = computed(() => ({
  cacheDir: preflight.data?.cacheDir || "",
  outputDir: preflight.data?.outputDir || "",
  deviceNode: preflight.data?.deviceNode || "",
  mp3Bitrate: preflight.data?.mp3Bitrate || DEFAULT_MP3_BITRATE,
  mp3TranscoderFound: preflight.data?.mp3TranscoderFound ?? false,
}));

const ready = computed(() => preflight.data?.ready ?? false);
const jobRunning = computed(() => job.job?.status === "running");
const indexedQualities = computed(() => preflight.data?.sources?.indexedQualities || []);

watch(
  () => runtime.value.cacheDir,
  (cacheDir) => {
    if (cacheDir && sources.rows.length === 0 && !sources.loading) {
      void sources.refetch(cacheDir);
    }
  },
  { immediate: true }
);

async function handleRefresh() {
  await preflight.refetch(true);
  if (runtime.value.cacheDir) {
    await sources.refetch(runtime.value.cacheDir);
  }
}

function buildExportPayload(): ExportPayload {
  let selectedSources = sources.rows
    .filter((row) => row.selected && row.cacheUuid)
    .map((row) => ({
      cacheUuid: row.cacheUuid as string,
      format: row.format || config.outputFormat,
    }));

  if (selectedSources.length === 0) {
    selectedSources = sources.rows
      .filter((row) => row.cacheUuid)
      .map((row) => ({
        cacheUuid: row.cacheUuid as string,
        format: row.format || config.outputFormat,
      }));
  }

  return {
    cacheDir: runtime.value.cacheDir,
    outputDir: runtime.value.outputDir,
    deviceNode: runtime.value.deviceNode,
    format: config.outputFormat,
    mp3Bitrate: config.mp3Bitrate,
    dryRun: config.dryRun,
    overwrite: config.overwrite,
    verifyAudio: config.verifyAudio,
    requireOutputMatch: config.requireOutputMatch,
    selectedSources,
  };
}

async function handleStartExport() {
  const payload = buildExportPayload();
  if (payload.selectedSources?.length === 0) return;
  job.start(await startExport(payload));
}

async function handleStartTarget() {
  const selected = targetSearch.matches.find(
    (m) => m.trackId === targetSearch.selectedTrackId
  );
  if (!selected) return;
  const payload: TargetPayload = {
    cacheDir: runtime.value.cacheDir,
    outputDir: runtime.value.outputDir,
    deviceNode: runtime.value.deviceNode,
    query: targetQuery.value || selected.title,
    artist: targetArtist.value || selected.artists,
    trackId: selected.trackId,
    target: targetVersion.value,
    timeout: targetTimeout.value,
    stableSeconds: 1,
    interval: 3,
    format: config.outputFormat === "playable" ? "auto" : config.outputFormat,
    selectionFormat: config.outputFormat === "playable" ? "auto" : config.outputFormat,
    mp3Bitrate: config.mp3Bitrate,
    dryRun: config.dryRun,
    overwrite: config.overwrite,
    verifyAudio: config.verifyAudio,
    requireOutputMatch: config.requireOutputMatch,
  };
  job.start(await startTargetJob(payload));
}
</script>

<template>
  <div class="min-h-screen bg-surface pb-12">
    <header class="border-b border-zinc-200 bg-white/80 backdrop-blur">
      <div class="mx-auto flex max-w-6xl items-center justify-between px-4 py-4">
        <h1 class="text-lg font-semibold tracking-tight text-zinc-900">
          SodaMusic Cache Dumper
        </h1>
        <div class="flex items-center gap-2">
          <Badge :tone="ready ? 'success' : preflight.loading ? 'neutral' : 'warning'">
            {{ ready ? "就绪" : preflight.loading ? "检测中" : "未就绪" }}
          </Badge>
          <Button
            variant="ghost"
            size="sm"
            aria-label="重新检测环境"
            :disabled="preflight.loading || sources.loading || jobRunning"
            @click="handleRefresh"
          >
            <PhArrowsClockwise :size="18" />
          </Button>
        </div>
      </div>
    </header>

    <main class="mx-auto max-w-6xl space-y-4 px-4 pt-6">
      <div
        v-if="preflight.error"
        class="rounded-[var(--radius-md)] border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
      >
        {{ preflight.error }}
      </div>

      <StatusCard
        :data="preflight.data"
        :loading="preflight.loading"
        @open-output="runtime.outputDir && openPath(runtime.outputDir, true)"
      />

      <ExportConfigBar
        :mp3-transcoder-found="runtime.mp3TranscoderFound"
        :output-dir="runtime.outputDir"
        :exportable="sources.exportable"
        :selected="sources.selected"
        :ready="ready"
        :job-running="jobRunning"
        @export="handleStartExport"
      />

      <JobProgress :state="job" />

      <ActionCenter :show-target="showTarget" @toggle="showTarget = !showTarget" />

      <TargetSearch
        v-if="showTarget"
        :state="targetSearch"
        :indexed-qualities="indexedQualities"
        :cache-dir="runtime.cacheDir"
        :query="targetQuery"
        :artist="targetArtist"
        :target="targetVersion"
        :timeout="targetTimeout"
        :job-running="jobRunning"
        @update:query="targetQuery = $event"
        @update:artist="targetArtist = $event"
        @update:target="targetVersion = $event"
        @update:timeout="targetTimeout = $event"
        @search="
          targetSearch.search({
            cacheDir: runtime.cacheDir,
            query: targetQuery,
            artist: targetArtist,
            target: targetVersion,
          })
        "
        @start="handleStartTarget"
      />

      <SourceList
        v-else
        :state="sources"
        :mp3-transcoder-found="runtime.mp3TranscoderFound"
        :job-running="jobRunning"
        :default-format="config.outputFormat"
      />

      <SettingsPanel />
    </main>
  </div>
</template>
