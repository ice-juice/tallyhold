import { onActivated, onMounted } from "vue";

/** 首次进入加载一次；从 keep-alive 再次进入时重新加载，避免天数和列表停在旧数据。 */
export function usePageLoad(load) {
  let firstActivation = true;
  onMounted(load);
  onActivated(() => {
    if (firstActivation) {
      firstActivation = false;
      return;
    }
    load();
  });
}
