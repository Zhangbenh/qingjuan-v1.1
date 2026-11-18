/** Browser requests and downloads use the build base; Vue Router paths stay internal. */
export function publicPath(path: string): string {
  return `${import.meta.env.BASE_URL}${path.replace(/^\/+/, "")}`;
}
