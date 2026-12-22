import { FileText, Image, Upload, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { uploadFile, type FileInfo } from "../api";
import { Problem } from "./ui";

const size = (bytes: number) =>
  bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3))} KB` : `${(bytes / 1e6).toFixed(1)} MB`;

/** Uploads files at once, so the plan can show what will happen with them. */
export function FilePicker({ files, onChange, accept }: {
  files: FileInfo[]; onChange: (files: FileInfo[]) => void; accept?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [over, setOver] = useState(false);

  const add = async (list: FileList | null) => {
    if (!list?.length) return;
    setError(null);
    setBusy(list.length);
    const added: FileInfo[] = [];
    for (const file of Array.from(list)) {
      try {
        added.push(await uploadFile(file));
      } catch (problem) {
        setError(problem);
      }
      setBusy((left) => left - 1);
    }
    onChange([...files, ...added.filter((entry) => !files.some((known) => known.id === entry.id))]);
  };
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    void add(event.dataTransfer.files);
  };

  return (
    <div>
      <div
        onDragOver={(event) => { event.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={drop}
        className={`flex flex-wrap items-center gap-4 rounded-xl border-2 border-dashed p-5 ${over ? "border-amber bg-raised" : "border-line"}`}
      >
        <button type="button" onClick={() => input.current?.click()} disabled={busy > 0}
          className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-line px-4 font-semibold hover:bg-raised disabled:opacity-50">
          <Upload className="size-5" aria-hidden="true" />Choose files
        </button>
        <span className="text-soft" role="status">
          {busy > 0 ? `Adding ${busy} ${busy === 1 ? "file" : "files"}` : "or drop them here. They stay on this computer."}
        </span>
        <input ref={input} type="file" multiple accept={accept} className="sr-only" tabIndex={-1} aria-hidden="true"
          onChange={(event) => { void add(event.target.files); event.target.value = ""; }} />
      </div>
      <Problem error={error} />
      {files.length > 0 && (
        <ul className="mt-3 divide-y divide-line border-y border-line">
          {files.map((file) => {
            const Icon = file.kind === "image" ? Image : FileText;
            return (
              <li key={file.id} className="flex items-center gap-3 py-2.5">
                <Icon className="size-5 shrink-0 text-soft" aria-hidden="true" />
                <span className="min-w-0 grow break-words">{file.name}</span>
                <span className="shrink-0 text-soft">{file.format}, {size(file.size)}</span>
                <button type="button" onClick={() => onChange(files.filter((entry) => entry.id !== file.id))}
                  aria-label={`Remove ${file.name}`} className="grid size-11 shrink-0 place-items-center rounded-lg hover:bg-raised">
                  <X className="size-5" aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
