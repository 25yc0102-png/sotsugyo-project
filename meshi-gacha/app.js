const { createApp, computed, nextTick, onBeforeUnmount, onMounted, ref, watch } = Vue;

const genres = [
  { id: "any", label: "おまかせ" },
  { id: "izakaya", label: "居酒屋" },
  { id: "ramen", label: "ラーメン" },
  { id: "cafe", label: "カフェ" },
];

const budgets = [
  { id: "cheap", label: "なるべく安く" },
  { id: "moderate", label: "手頃" },
  { id: "any", label: "気にしない" },
];

const appetites = [
  { id: "light", label: "軽めに食べたい" },
  { id: "normal", label: "ふつうに食べたい" },
  { id: "hearty", label: "がっつり食べたい" },
];

const moods = [
  { id: "calm", label: "落ち着いた" },
  { id: "lively", label: "にぎやか" },
];

const cuisines = [
  { id: "chinese", label: "中華" },
  { id: "yakitori", label: "焼き鳥" },
  { id: "seafood", label: "海鮮" },
  { id: "kushikatsu", label: "串揚げ・串カツ" },
  { id: "washoku", label: "和食" },
];

const ranges = [
  { meters: 500, label: "500m" },
  { meters: 1000, label: "1km" },
  { meters: 2000, label: "2km" },
  { meters: 3000, label: "3km" },
];

const budgetLabels = Object.fromEntries(budgets.map(({ id, label }) => [id, label]));
const genreLabels = Object.fromEntries(genres.map(({ id, label }) => [id, label]));
const appetiteLabels = Object.fromEntries(appetites.map(({ id, label }) => [id, label]));
const allowedMoods = new Set(moods.map(({ id }) => id));
const allowedCuisines = new Set(cuisines.map(({ id }) => id));
const allowedAppetites = new Set(appetites.map(({ id }) => id));

async function searchShops(criteria) {
  const validCriteria = criteria
    && ["any", "izakaya", "ramen", "cafe"].includes(criteria.genre)
    && ["cheap", "moderate", "any"].includes(criteria.budget)
    && allowedAppetites.has(criteria.appetite)
    && [500, 1000, 2000, 3000].includes(criteria.rangeMeters)
    && criteria.location
    && ["current", "place"].includes(criteria.location.kind)
    && (criteria.location.kind === "current"
      ? Number.isFinite(criteria.location.latitude) && Number.isFinite(criteria.location.longitude)
      : typeof criteria.location.query === "string" && criteria.location.query.trim().length > 0)
    && Array.isArray(criteria.moods)
    && criteria.moods.every((mood) => allowedMoods.has(mood))
    && Array.isArray(criteria.cuisines)
    && criteria.cuisines.every((cuisine) => allowedCuisines.has(cuisine));

  if (!validCriteria) {
    throw new TypeError("検索条件が正しくありません。選択内容を確認してください。");
  }

  const budgetMap = {
    cheap: "under3000",
    moderate: "3001to5000",
    any: "any",
  };
  const location = criteria.location.kind === "current"
    ? { lat: criteria.location.latitude, lng: criteria.location.longitude }
    : { place: criteria.location.query };

  const response = await fetch("/api/shops/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      genre: criteria.genre,
      appetite: criteria.appetite,
      budget: budgetMap[criteria.budget],
      rangeMeters: criteria.rangeMeters,
      moods: criteria.moods,
      cuisines: criteria.cuisines,
      ...location,
    }),
  });

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || "店舗検索に失敗しました。しばらくしてからもう一度お試しください。");
  }

  const data = await response.json();
  return data.shops;
}

createApp({
  setup() {
    const step = ref(1);
    const screen = ref("questions");
    const locationMode = ref("current");
    const currentLocation = ref(null);
    const locationQuery = ref("");
    const locationError = ref("");
    const isLocating = ref(false);
    const genre = ref("izakaya");
    const budget = ref("cheap");
    const appetite = ref("normal");
    const rangeMeters = ref(1000);
    const selectedMoods = ref([]);
    const selectedCuisines = ref([]);
    const candidateShops = ref([]);
    const drawnShops = ref([]);
    const selectedShop = ref(null);
    const shopDetailDialogElement = ref(null);
    const shopDetailCloseButton = ref(null);
    const historyDialogOpen = ref(false);
    const historyDialogElement = ref(null);
    const historyCloseButton = ref(null);
    const decisionHistory = ref([]);
    const isLoadingHistory = ref(false);
    const historyLoadError = ref("");
    const isSavingDecision = ref(false);
    const historySaveStatus = ref("");
    const historySaveError = ref("");
    const hasPulledLeverOnce = ref(false);
    const leverControlElement = ref(null);
    const leverSpotlightStyle = ref({});
    const failedShopPhotos = ref({});
    const reelRunning = ref([false, false, false]);
    const reelStopCount = ref(0);
    const isSearching = ref(false);
    const isSpinning = ref(false);
    const isPulling = ref(false);
    const resultMessage = ref("条件を選んで、ガチャを回してください。");
    const slotStatus = ref("条件に合うお店を探します");
    const errorMessage = ref("");
    const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

    const isIzakaya = computed(() => genre.value === "izakaya");
    const stepTitle = computed(() => {
      if (step.value === 1) return "お店を探す場所は？";
      if (step.value === 2) return "予算を決めて";
      if (step.value === 3) return "腹具合を教えて";
      if (step.value === 4) return "ジャンルを選んで";
      return "最後に、好みと範囲を選んで";
    });
    const stepName = computed(() => {
      return ["場所", "予算", "腹具合", "ジャンル", "好み・範囲"][step.value - 1];
    });
    const selectedGenreLabel = computed(() => genreLabels[genre.value] ?? "");
    const selectedBudgetLabel = computed(() => budgetLabels[budget.value] ?? "");
    const selectedAppetiteLabel = computed(() => appetiteLabels[appetite.value] ?? "");
    const selectedRangeLabel = computed(
      () => ranges.find((option) => option.meters === rangeMeters.value)?.label ?? "",
    );
    const selectedLocationLabel = computed(() => (
      locationMode.value === "place" ? locationQuery.value.trim() : "現在地"
    ));
    const locationStatus = computed(() => {
      if (locationMode.value === "current" && currentLocation.value) {
        return "現在地を取得しました。位置情報はこの画面を開いている間だけ使います。";
      }
      if (locationMode.value === "place" && locationQuery.value.trim()) {
        return `検索地点：「${locationQuery.value.trim()}」`;
      }
      return "現在地を使うか、駅名・地名を入力してください。";
    });
    const canContinueFromLocation = computed(() => (
      (locationMode.value === "current" && currentLocation.value !== null)
      || (
        locationMode.value === "place"
        && locationQuery.value.trim().length > 0
        && !invalidPlaceQuery.value
      )
    ));
    const invalidPlaceQuery = computed(() => {
      const query = locationQuery.value.trim().normalize("NFKC");
      return query.length > 0 && /^[\p{N}\s.,\/-]+$/u.test(query);
    });
    const searchLocation = computed(() => {
      if (locationMode.value === "current" && currentLocation.value) {
        return { kind: "current", ...currentLocation.value };
      }
      if (locationMode.value === "place" && locationQuery.value.trim()) {
        return { kind: "place", query: locationQuery.value.trim() };
      }
      return null;
    });
    const shopDirectionsUrl = computed(() => {
      const shop = selectedShop.value;
      const origin = searchLocation.value;
      if (!shop || !origin) return "";

      const originQuery = origin.kind === "current"
        ? `${origin.latitude},${origin.longitude}`
        : origin.query;
      const destinationQuery = [shop.name, shop.address].filter(Boolean).join(" ");
      const params = new URLSearchParams({
        api: "1",
        origin: originQuery,
        destination: destinationQuery,
      });
      return `https://www.google.com/maps/dir/?${params.toString()}`;
    });
    const resultContext = computed(
      () => `${selectedLocationLabel.value}・${selectedBudgetLabel.value}・${selectedAppetiteLabel.value}・${selectedGenreLabel.value}・${selectedRangeLabel.value}`,
    );
    const reelDisplayShops = computed(() => (
      drawnShops.value.length > 0 ? drawnShops.value : candidateShops.value.slice(0, 3)
    ));
    const firstDrawPromptVisible = computed(() => (
      screen.value === "results"
      && !isSearching.value
      && candidateShops.value.length > 0
      && !hasPulledLeverOnce.value
    ));
    let shopDetailsTrigger = null;
    let historyDialogTrigger = null;
    let previousBodyOverflow = "";
    async function openShopDetails(shop, event) {
      if (isSpinning.value || !drawnShops.value.some((result) => result.id === shop.id)) return;
      historySaveStatus.value = "";
      historySaveError.value = "";
      shopDetailsTrigger = event.currentTarget;
      previousBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      selectedShop.value = shop;
      await nextTick();
      shopDetailCloseButton.value?.focus();
    }

    function closeShopDetails() {
      if (!selectedShop.value) return;
      selectedShop.value = null;
      document.body.style.overflow = previousBodyOverflow;
      const trigger = shopDetailsTrigger;
      shopDetailsTrigger = null;
      nextTick(() => {
        if (trigger?.isConnected) trigger.focus();
      });
    }

    function handleShopDetailKeydown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeShopDetails();
        return;
      }
      if (event.key !== "Tab" || !shopDetailDialogElement.value) return;

      const focusable = [...shopDetailDialogElement.value.querySelectorAll("button:not(:disabled), a[href]")];
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    async function loadDecisionHistory() {
      isLoadingHistory.value = true;
      historyLoadError.value = "";
      try {
        const response = await fetch("/api/history", {
          credentials: "same-origin",
          headers: { Accept: "application/json" },
        });
        if (!response.ok) {
          throw new Error(`履歴を読み込めませんでした（HTTP ${response.status}）。`);
        }

        const history = await response.json();
        const isValidHistory = Array.isArray(history) && history.every((item) => (
          item
          && typeof item.id === "string"
          && typeof item.shopId === "string"
          && typeof item.shopName === "string"
          && (typeof item.genreLabel === "string" || item.genreLabel === null)
          && typeof item.selectedAt === "string"
          && Number.isFinite(Date.parse(item.selectedAt))
        ));
        if (!isValidHistory) {
          throw new Error("履歴データの形式が正しくありません。");
        }
        decisionHistory.value = history;
      } catch (error) {
        historyLoadError.value = error instanceof Error
          ? error.message
          : "履歴の読み込みに失敗しました。";
      } finally {
        isLoadingHistory.value = false;
      }
    }

    async function openDecisionHistory(event) {
      historyDialogTrigger = event.currentTarget;
      previousBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      historyDialogOpen.value = true;
      await nextTick();
      historyCloseButton.value?.focus();
      await loadDecisionHistory();
    }

    function closeDecisionHistory() {
      if (!historyDialogOpen.value) return;
      historyDialogOpen.value = false;
      document.body.style.overflow = previousBodyOverflow;
      const trigger = historyDialogTrigger;
      historyDialogTrigger = null;
      nextTick(() => {
        if (trigger?.isConnected) trigger.focus();
      });
    }

    function handleHistoryDialogKeydown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeDecisionHistory();
        return;
      }
      if (event.key !== "Tab" || !historyDialogElement.value) return;

      const focusable = [...historyDialogElement.value.querySelectorAll("button:not(:disabled), a[href]")];
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    async function recordDecision(shop) {
      if (!shop || isSavingDecision.value) return;
      historySaveStatus.value = "";
      historySaveError.value = "";
      isSavingDecision.value = true;
      try {
        const response = await fetch("/api/history", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            shopId: shop.id,
            shopName: shop.name,
            genreLabel: shop.genreLabel,
          }),
        });
        if (!response.ok) {
          throw new Error(`履歴を保存できませんでした（HTTP ${response.status}）。`);
        }
        historySaveStatus.value = "決めたお店を履歴に保存しました。";
      } catch (error) {
        historySaveError.value = error instanceof Error
          ? error.message
          : "履歴の保存に失敗しました。";
      } finally {
        isSavingDecision.value = false;
      }
    }

    function formatHistoryDate(value) {
      return new Intl.DateTimeFormat("ja-JP", {
        year: "numeric",
        month: "numeric",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      }).format(new Date(value));
    }

    let spotlightRefreshTimer = null;
    function updateLeverSpotlight() {
      if (!firstDrawPromptVisible.value || !leverControlElement.value) return;
      const bounds = leverControlElement.value.getBoundingClientRect();
      leverSpotlightStyle.value = {
        "--lever-x": `${bounds.left + bounds.width / 2}px`,
        "--lever-y": `${bounds.top + bounds.width * 0.34}px`,
      };
    }

    watch(firstDrawPromptVisible, async (isVisible) => {
      if (spotlightRefreshTimer !== null) {
        window.clearTimeout(spotlightRefreshTimer);
        spotlightRefreshTimer = null;
      }
      if (!isVisible) return;
      await nextTick();
      updateLeverSpotlight();
      spotlightRefreshTimer = window.setTimeout(() => {
        updateLeverSpotlight();
        spotlightRefreshTimer = null;
      }, 500);
    });

    onMounted(() => {
      window.addEventListener("resize", updateLeverSpotlight);
      window.addEventListener("scroll", updateLeverSpotlight, true);
    });

    onBeforeUnmount(() => {
      window.removeEventListener("resize", updateLeverSpotlight);
      window.removeEventListener("scroll", updateLeverSpotlight, true);
      if (spotlightRefreshTimer !== null) window.clearTimeout(spotlightRefreshTimer);
      if (selectedShop.value || historyDialogOpen.value) document.body.style.overflow = previousBodyOverflow;
    });
    const resultHeading = computed(() => (
      drawnShops.value.length > 0 || candidateShops.value.length === 0
        ? "本日の抽選結果"
        : "抽選候補"
    ));
    const leverActionLabel = computed(() => {
      if (isSpinning.value || isSearching.value || isPulling.value) return "抽選中です";
      return drawnShops.value.length > 0 ? "もう一度回す" : "レバーを引いて抽選開始";
    });
    const leverControlCaption = computed(() => {
      if (isSpinning.value || isSearching.value || isPulling.value) return "抽選中…";
      if (firstDrawPromptVisible.value) return "レバーを引く";
      return drawnShops.value.length > 0 ? "もう一度回す" : "レバーを引く";
    });
    const resultCount = computed(
      () => String(drawnShops.value.length || candidateShops.value.length),
    );
    const resultMessageVisible = computed(
      () => drawnShops.value.length === 0 && candidateShops.value.length === 0,
    );
    const cabinetDescription = computed(() => {
      if (drawnShops.value.length === 0) {
        if (candidateShops.value.length > 0) {
          return `めしガチャのスロットマシン。${candidateShops.value.length}店の候補があります。レバーを引いて抽選できます。`;
        }
        return `めしガチャのスロットマシン。${slotStatus.value}`;
      }

      const results = drawnShops.value.map((shop, index) => (
        reelRunning.value[index]
          ? `${index + 1}本目は候補店を抽選中`
          : `${index + 1}本目は${shop.name}`
      ));
      return `めしガチャのスロットマシン。${results.join("、")}`;
    });

    function handleShopPhotoError(shopId) {
      failedShopPhotos.value = { ...failedShopPhotos.value, [shopId]: true };
    }

    function getReelCandidates(index) {
      const winner = drawnShops.value[index];
      if (!winner) {
        if (candidateShops.value.length === 0) return [];
        return Array.from({ length: 5 }, (_, position) => (
          candidateShops.value[position % candidateShops.value.length]
        ));
      }
      const candidates = candidateShops.value.filter((shop) => shop.id !== winner.id);
      const reelShops = [winner, ...candidates];
      return Array.from({ length: 5 }, (_, position) => {
        const shop = reelShops[position % reelShops.length];
        return shop;
      });
    }

    function toggleSelection(selection, value) {
      selection.value = selection.value.includes(value)
        ? selection.value.filter((item) => item !== value)
        : [...selection.value, value];
    }

    function toggleMood(value) {
      toggleSelection(selectedMoods, value);
    }

    function toggleCuisine(value) {
      toggleSelection(selectedCuisines, value);
    }

    function selectManualLocation() {
      locationMode.value = "place";
      currentLocation.value = null;
      locationError.value = "";
    }

    function useCurrentLocation() {
      locationError.value = "";
      if (!navigator.geolocation) {
        locationError.value = "このブラウザーでは位置情報を利用できません。駅名・地名を入力してください。";
        return;
      }

      isLocating.value = true;
      navigator.geolocation.getCurrentPosition(
        ({ coords }) => {
          currentLocation.value = {
            latitude: coords.latitude,
            longitude: coords.longitude,
          };
          locationMode.value = "current";
          locationQuery.value = "";
          isLocating.value = false;
        },
        (error) => {
          locationError.value = error.code === error.PERMISSION_DENIED
            ? "位置情報が許可されませんでした。駅名・地名を入力して検索できます。"
            : "現在地を取得できませんでした。駅名・地名を入力して検索できます。";
          isLocating.value = false;
        },
        { enableHighAccuracy: false, maximumAge: 60_000, timeout: 10_000 },
      );
    }

    function wait(milliseconds) {
      return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
    }

    function shuffle(items) {
      // チェーン店は重みを下げ、腹具合に合う店は重みを上げて抽選する（除外はしない）。
      return [...items]
        .map((shop) => ({
          shop,
          key: Math.random() ** (1 / ((shop.isChain ? 0.25 : 1) * (shop.appetiteMatch ? 2 : 1))),
        }))
        .sort((a, b) => b.key - a.key)
        .map(({ shop }) => shop);
    }

    async function revealDraw() {
      const previousIds = new Set(drawnShops.value.map((shop) => shop.id));
      const freshCandidates = candidateShops.value.filter((shop) => !previousIds.has(shop.id));
      const pool = freshCandidates.length >= 3 ? freshCandidates : candidateShops.value;
      drawnShops.value = shuffle(pool).slice(0, 3);
      reelRunning.value = drawnShops.value.map(() => true);
      reelStopCount.value = 0;
      isSpinning.value = true;
      resultMessage.value = "リールを回しています…";
      slotStatus.value = "リールが回転中です";

      for (let index = 0; index < drawnShops.value.length; index += 1) {
        if (!reducedMotion) await wait([760, 600, 600][index]);
        reelRunning.value[index] = false;
        reelStopCount.value = index + 1;
      }

      isSpinning.value = false;
      reelRunning.value = [false, false, false];
      slotStatus.value = drawnShops.value.length === 3
        ? "店名を選ぶと詳細を確認できます"
        : `条件に合う候補は${drawnShops.value.length}店でした。範囲を広げてみてください`;
    }

    async function startSearch() {
      if (isSearching.value) return;

      hasPulledLeverOnce.value = false;
      isSearching.value = true;
      errorMessage.value = "";
      reelStopCount.value = 0;
      screen.value = "results";
      candidateShops.value = [];
      drawnShops.value = [];
      resultMessage.value = "バックエンドから候補を集めています…";
      slotStatus.value = "候補を集めています…";

      try {
        candidateShops.value = await searchShops({
          location: searchLocation.value,
          genre: genre.value,
          budget: budget.value,
          appetite: appetite.value,
          rangeMeters: rangeMeters.value,
          moods: selectedMoods.value,
          cuisines: selectedCuisines.value,
        });

        if (candidateShops.value.length === 0) {
          resultMessage.value = "条件に合うお店がありません。検索範囲を広げてみてください。";
          slotStatus.value = "候補が見つかりませんでした";
          return;
        }

        resultMessage.value = "";
        slotStatus.value = `${candidateShops.value.length}店の候補が見つかりました。レバーを引いて抽選してください`;
      } catch (error) {
        errorMessage.value = error instanceof Error
          ? error.message
          : "検索に失敗しました。条件を確認して、もう一度お試しください。";
        resultMessage.value = errorMessage.value;
        slotStatus.value = "検索に失敗しました";
      } finally {
        isSearching.value = false;
      }
    }

    async function reroll() {
      if (isSearching.value || isPulling.value || isSpinning.value || candidateShops.value.length === 0) return;

      hasPulledLeverOnce.value = true;
      isPulling.value = true;
      slotStatus.value = "ガコン！ レバー作動、リール回転中！";
      if (!reducedMotion) await wait(440);
      isPulling.value = false;
      await revealDraw();
    }

    function goBack() {
      step.value = Math.max(1, step.value - 1);
    }

    function changeConditions() {
      closeShopDetails();
      step.value = 1;
      screen.value = "questions";
      errorMessage.value = "";
    }

    return {
      appetite,
      appetites,
      budgets,
      candidateShops,
      cabinetDescription,
      cuisines,
      canContinueFromLocation,
      drawnShops,
      errorMessage,
      failedShopPhotos,
      decisionHistory,
      firstDrawPromptVisible,
      formatHistoryDate,
      genre,
      genres,
      handleHistoryDialogKeydown,
      isIzakaya,
      isLocating,
      isLoadingHistory,
      isSavingDecision,
      invalidPlaceQuery,
      leverControlElement,
      leverActionLabel,
      leverControlCaption,
      leverSpotlightStyle,
      isPulling,
      isSearching,
      isSpinning,
      locationError,
      locationQuery,
      locationStatus,
      moods,
      rangeMeters,
      ranges,
      reelRunning,
      reelStopCount,
      resultContext,
      resultCount,
      resultHeading,
      resultMessage,
      resultMessageVisible,
      selectedShop,
      shopDetailDialogElement,
      shopDetailCloseButton,
      shopDirectionsUrl,
      historyDialogOpen,
      historyDialogElement,
      historyCloseButton,
      historyLoadError,
      historySaveStatus,
      historySaveError,
      getReelCandidates,
      handleShopPhotoError,
      openShopDetails,
      closeShopDetails,
      handleShopDetailKeydown,
      openDecisionHistory,
      closeDecisionHistory,
      loadDecisionHistory,
      recordDecision,
      reelDisplayShops,
      screen,
      selectedLocationLabel,
      selectedCuisines,
      selectedMoods,
      slotStatus,
      step,
      stepName,
      stepTitle,
      selectManualLocation,
      startSearch,
      toggleCuisine,
      toggleMood,
      useCurrentLocation,
      goBack,
      changeConditions,
      reroll,
    };
  },
}).mount("#app");
