/** Only settings people actually need to see. Technical contracts stay in docs. */
export const settingsSections = [
  { id: "appearance", label: "外观" },
  { id: "models", label: "模型与账户" },
] as const;

export type SettingsSection = (typeof settingsSections)[number]["id"];

export function settingsSection(id: string): SettingsSection {
  return settingsSections.find((section) => section.id === id)?.id ?? "appearance";
}
