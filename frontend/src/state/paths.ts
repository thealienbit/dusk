/** A file's name, and the folder it is in. The folder is empty at the top level. */
export function splitPath(path: string): { name: string; folder: string } {
  const nameStart = path.lastIndexOf("/") + 1;
  return { name: path.slice(nameStart), folder: path.slice(0, Math.max(0, nameStart - 1)) };
}
