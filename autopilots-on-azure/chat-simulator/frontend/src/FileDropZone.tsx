import { useState, type DragEvent, type HTMLAttributes } from "react";
import { ArrowUpload20Regular } from "@fluentui/react-icons";

const carriesFiles = (event: DragEvent<HTMLElement>) => Array.from(event.dataTransfer.types).includes("Files");

/** A conversation area that accepts files dropped from the desktop and hands them to its composer. */
export function FileDropZone({ as: Element = "section", enabled = true, onFiles, className, children, ...rest }:
  HTMLAttributes<HTMLElement> & { as?: "section" | "aside"; enabled?: boolean; onFiles: (files: File[]) => void }) {
  const [dragging, setDragging] = useState(false);
  const accept = (event: DragEvent<HTMLElement>) => {
    if (!enabled || !carriesFiles(event)) return false;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    return true;
  };
  return <Element {...rest} className={`${className ?? ""} file-drop-zone`}
    onDragEnter={(event) => { if (accept(event)) setDragging(true); }}
    onDragOver={(event) => { if (accept(event)) setDragging(true); }}
    onDragLeave={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
    }}
    onDrop={(event) => {
      if (!accept(event)) return;
      setDragging(false);
      const files = Array.from(event.dataTransfer.files);
      if (files.length) onFiles(files);
    }}>
    {children}
    {enabled && dragging && <div className="drop-overlay" data-testid="drop-overlay">
      <ArrowUpload20Regular /><span>Drop files to attach</span></div>}
  </Element>;
}
