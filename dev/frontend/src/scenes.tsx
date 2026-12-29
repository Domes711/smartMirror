// Scenes for the panel Placement: loading, unsaved changes, settings of a
// module and the preview on the mirror.
import { useEffect, useRef, useState } from "react";
import type { Live, Payload } from "./api";
import { useQuery } from "./ui";

export interface ProfileModule {
  profileModuleId: number;
  moduleId: number;
  moduleName: string;
  placement: string;
  values: Record<string, unknown>;
}

export interface Place {
  profileModuleId: number;
  position: string;
}

export interface Scene {
  sceneId: number | null;
  label: string;
  fromCron: string | null;
  toCron: string | null;
  modules: Place[];
}

export interface CatalogModule {
  moduleId: number;
  moduleName: string;
  label: string;
}

export type Run = (feature: string, command: string, payload: Payload) => Promise<boolean>;

/** Scenes of a profile. Changes stay here until they are saved, also when
 * something else about the profile changes meanwhile. */
export function useScenes(profileId: number, changes: Live["changes"], run: Run) {
  const saved = useQuery("data", "scenes-get", profileId ? { profileId } : null, changes.scenes);
  const [draft, setDraft] = useState<{ profileId: number; scenes: Scene[] } | null>(null);
  const isSaved = useRef(false);
  const unsaved = draft?.profileId === profileId ? draft.scenes : null;

  // The draft goes away when its saved version arrives, so nothing blinks.
  useEffect(() => {
    if (isSaved.current) setDraft(null);
    isSaved.current = false;
  }, [saved]);

  const scenes = unsaved ?? (saved?.scenes ?? []) as Scene[];
  const setScenes = (changed: Scene[]) => {
    isSaved.current = false;
    setDraft({ profileId, scenes: changed });
  };
  const save = async () => {
    const payload = scenes.map((s) => ({ ...s, modules: s.modules.map((m, sort) => ({ ...m, sort })) }));
    isSaved.current = true;
    const done = await run("data", "scenes-save", { profileId, scenes: payload });
    if (!done) isSaved.current = false;
    return done;
  };
  return {
    scenes, setScenes, save,
    modules: (saved?.profileModules ?? []) as ProfileModule[],
    isChanged: unsaved !== null,
    discard: () => setDraft(null),
  };
}

/** Shows the scene on the mirror after every change. The mirror ends the
 * preview itself when this page disappears. */
export function usePreview(scene: Scene | undefined, time: string, run: Run) {
  const [on, setOn] = useState(false);
  const shown = on && scene ? JSON.stringify({
    layout: scene.modules, scene: { name: scene.label, time, eyebrow: "ÚPRAVA SCÉNY" },
  }) : "";
  useEffect(() => { if (shown) run("core", "preview", JSON.parse(shown)); }, [shown, run]);
  const change = (value: boolean) => {
    setOn(value);
    if (!value) run("core", "preview", { exit: true });
  };
  return [on, change] as const;
}

/** Modules that are on the mirror and can be added to a profile. */
export function useInstalled(reload: unknown) {
  const page = useQuery("data", "catalog-list",
    { offset: 0, limit: 100, search: "", tag: "", installed: true }, reload);
  return (page?.modules ?? []) as CatalogModule[];
}

export interface Field {
  key: string;
  label: string;
  required: boolean;
  fieldType: string;
}

export function Fields({ fields, values, onChange }: {
  fields: Field[];
  values: Record<string, unknown>;
  onChange: (values: Record<string, unknown>) => void;
}) {
  return fields.map((f) => (
    <input key={f.key} aria-label={f.label} placeholder={f.label + (f.required ? " *" : "")}
      type={f.fieldType === "password" ? "password" : "text"} autoComplete="off"
      value={String(values[f.key] ?? "")}
      onChange={(e) => onChange({ ...values, [f.key]: e.target.value })} />
  ));
}
