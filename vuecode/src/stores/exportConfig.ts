import { reactive } from "vue";
import { DEFAULT_MP3_BITRATE } from "@/lib/constants";

export type ExportConfig = {
  outputFormat: string;
  mp3Bitrate: number;
  dryRun: boolean;
  overwrite: boolean;
  verifyAudio: boolean;
  requireOutputMatch: boolean;
};

const config = reactive<ExportConfig>({
  outputFormat: "playable",
  mp3Bitrate: DEFAULT_MP3_BITRATE,
  dryRun: false,
  overwrite: false,
  verifyAudio: false,
  requireOutputMatch: false,
});

export function useExportConfig(): ExportConfig {
  return config;
}
