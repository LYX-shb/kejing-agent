import { test, expect, Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const accounts = JSON.parse(
  readFileSync(
    new URL("../../.local/demo-accounts.json", import.meta.url),
    "utf8",
  ),
);

async function choose(page: Page, both = false) {
  await page.getByRole("button", { name: "选择培养方案", exact: true }).click();
  await page.getByRole("checkbox", { name: /演示软件工程/ }).check();
  if (both) await page.getByRole("checkbox", { name: /演示数据科学/ }).check();
  await page.getByRole("button", { name: /使用所选方案/ }).click();
}
async function login(page: Page, role = "member") {
  await page.getByRole("button", { name: "登录", exact: true }).first().click();
  const dialog = page.getByRole("dialog", { name: "登录课径" });
  await dialog
    .getByLabel("账号", { exact: true })
    .fill(accounts[role].username);
  await dialog
    .getByLabel("密码", { exact: true })
    .fill(accounts[role].password);
  await dialog.getByRole("button", { name: "登录", exact: true }).click();
  await expect(dialog).toBeHidden();
}
test("访客查询有原文引用，手机与桌面共用入口", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: /从培养方案/ }),
  ).toBeInViewport();
  await expect(page.locator(".mode-badge")).toHaveText("原文证据模式");
  await choose(page);
  await page
    .getByRole("textbox", { name: "向课径提问" })
    .fill("程序设计基础 学分");
  await page.getByRole("button", { name: "发送问题" }).click();
  await expect(page.locator(".citations button").first()).toBeVisible();
  await page.locator(".citations button").first().click();
  await expect(
    page.getByRole("complementary", { name: "原文证据" }),
  ).toContainText("000101");
  await expect(page.locator(".answer-text")).toContainText("必修 3 学分");
  await page.getByRole("button", { name: "关闭原文证据" }).click();
  await page.screenshot({ path: "test-results/chat-desktop.png" });
  expect(errors).toEqual([]);
});
test("专业比较使用完整表并保留同号学分差异", async ({ page }) => {
  await page.goto("/");
  await choose(page, true);
  await page
    .getByRole("navigation", { name: "工作区" })
    .getByRole("button", { name: "专业比较" })
    .click();
  await expect(page.getByRole("table")).toContainText("程序设计基础");
  await expect(page.locator(".credit-breakdown").first()).toContainText(
    "实践教育",
  );
  await page.getByText("逐项比较培养要求与原文依据").click();
  await expect(page.locator(".requirements-grid")).toContainText("任选模块");
  await page.getByText("逐项比较培养要求与原文依据").click();
  const row = page.getByRole("row").filter({ hasText: "000101" });
  await expect(row).toContainText("3 学分");
  await expect(row).toContainText("2 学分");
  await page.getByRole("button", { name: "共同课程号", exact: true }).click();
  await expect(page.locator(".pagination")).toContainText("共 3 项");
  await page.screenshot({ path: "test-results/comparison-desktop.png" });
});
test("个人核验去重、保留未知、会话保存且退出后清空", async ({ page }) => {
  await page.goto("/");
  await login(page);
  await choose(page);
  await page
    .getByRole("navigation", { name: "工作区" })
    .getByRole("button", { name: "我的修读" })
    .click();
  await page
    .getByLabel("课程记录", { exact: true })
    .fill("000101,通过,3\n000101,通过,3\n999999,通过,1");
  await page.getByRole("button", { name: "核对并保存" }).click();
  await expect(page.locator(".credit-result")).toContainText("3");
  await expect(page.locator(".study-result")).toContainText("无法判断");
  await expect(page.locator(".study-result")).toContainText("999999");
  await page.getByRole("button", { name: "带着结果继续提问" }).click();
  await page.getByRole("button", { name: "发送问题" }).click();
  await expect(page.locator(".assistant-message")).toBeVisible();
  await expect(page.locator(".history-list button").first()).toBeVisible();
  await page.getByRole("button", { name: "退出", exact: true }).click();
  await expect(page.locator(".history-list button")).toHaveCount(0);
  await expect(page.locator(".assistant-message")).toHaveCount(0);
  expect(
    await page.evaluate(() => localStorage.length + sessionStorage.length),
  ).toBe(0);
});
test("管理员可预览待审方案，普通访客看不到", async ({ page }) => {
  await page.goto("/");
  await login(page, "admin");
  await page.getByRole("button", { name: "选择培养方案", exact: true }).click();
  await page.getByRole("checkbox", { name: "预览待审核资料" }).check();
  await expect(
    page.getByRole("checkbox", { name: /演示软件工程/ }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await page
    .getByRole("button", { name: "资料管理", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "让每个版本都有来处。" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "退出", exact: true }).click();
  await page.getByRole("button", { name: "选择培养方案", exact: true }).click();
  await expect(
    page.getByRole("checkbox", { name: "预览待审核资料" }),
  ).toHaveCount(0);
});
test("手机布局无横向溢出，键盘可关闭弹窗并退出", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await choose(page);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await login(page);
  await expect(
    page.getByRole("button", { name: "退出", exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/mobile.png" });
  await page
    .getByRole("textbox", { name: "向课径提问" })
    .fill("程序设计基础 学分");
  await page.getByRole("button", { name: "发送问题" }).click();
  await expect(page.locator(".assistant-message")).toBeVisible();
  await expect(page.getByLabel("历史对话", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "新对话", exact: true })
    .first()
    .click();
  await expect(page.locator(".assistant-message")).toHaveCount(0);
  const history = page.getByLabel("历史对话", { exact: true });
  const value = await history.locator("option").nth(1).getAttribute("value");
  await history.selectOption(value!);
  await expect(page.locator(".assistant-message").first()).toBeVisible();
  await page.getByRole("button", { name: "退出", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "登录", exact: true }),
  ).toBeVisible();
});

test("退出后晚到的旧账号历史不会重新显示", async ({ page }) => {
  let release!: () => void;
  let began!: () => void;
  const blocked = new Promise<void>((resolve) => {
    release = resolve;
  });
  const entered = new Promise<void>((resolve) => {
    began = resolve;
  });
  await page.route("**/api/conversations?limit=50", async (route) => {
    began();
    await blocked;
    await route.fulfill({
      json: [
        { id: "00000000-0000-0000-0000-000000000001", title: "旧账号晚到历史" },
      ],
    });
  });
  try {
    await page.goto("/");
    await login(page);
    await entered;
    await page.getByRole("button", { name: "退出", exact: true }).click();
  } finally {
    release();
  }
  await expect(page.getByText("旧账号晚到历史", { exact: true })).toHaveCount(
    0,
  );
  await expect(page.locator(".history-list")).toContainText("登录后");
});

test("历史比较保持原有版本，换专业后可切回当前选择", async ({ page }) => {
  await page.goto("/");
  await choose(page, true);
  await page
    .getByRole("textbox", { name: "向课径提问" })
    .fill("这两个专业有什么区别？");
  await page.getByRole("button", { name: "发送问题" }).click();
  await expect(page.locator(".answer-text")).toContainText("3 个共同课程号");
  await page.locator(".scope-button").click();
  await page.getByRole("checkbox", { name: /演示数据科学/ }).uncheck();
  await page.getByRole("button", { name: /使用所选方案/ }).click();
  await page.getByRole("button", { name: "展开完整课程比较" }).click();
  await expect(page.getByRole("table")).toContainText("演示数据科学");
  await page.getByRole("button", { name: "切换到当前选择" }).click();
  await expect(page.getByText("选择至少两个培养方案")).toBeVisible();
});

test("完整记录只显示必修课缺项，选修按要求显示学分差额", async ({ page }) => {
  await page.goto("/");
  await login(page);
  await choose(page);
  await page
    .getByRole("navigation", { name: "工作区" })
    .getByRole("button", { name: "我的修读" })
    .click();
  await page.getByLabel("课程记录", { exact: true }).fill("010001,通过,1");
  await page.getByRole("checkbox", { name: "我提供的是完整修读记录" }).check();
  await page.getByRole("button", { name: "核对并保存" }).click();
  const core = page.getByRole("row").filter({ hasText: "专业核心" });
  await expect(core).toContainText("还差 3 学分");
  await core.locator("summary").click();
  await expect(core).toContainText("000101 程序设计基础");
  const elective = page.getByRole("row").filter({ hasText: "任选模块" });
  await expect(elective).toContainText("还差 3 学分");
  await expect(elective.locator("summary")).toHaveCount(0);
  await page.getByRole("button", { name: "带着结果继续提问" }).click();
  await page.getByRole("button", { name: "发送问题" }).click();
  await expect(page.locator(".answer-text")).toContainText(
    "专业核心（还差 3 学分）",
  );
  await page.getByRole("button", { name: "退出", exact: true }).click();
});

if (process.env.KEJING_LOCAL_REVIEW === "1") {
  test("本机管理员预览真实方案，逐条核对操作系统并退出", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator(".mode-badge")).toHaveText("原文证据模式");
    await login(page, "admin");
    await page.locator(".scope-button").click();
    await page.getByRole("checkbox", { name: "预览待审核资料" }).check();
    await expect(
      page.getByRole("checkbox", { name: /华南农业大学/ }),
    ).toHaveCount(8);
    await page.getByRole("checkbox", { name: /计算机科学与技术/ }).check();
    await page.getByRole("checkbox", { name: /信息与计算科学/ }).check();
    await page.getByRole("button", { name: /使用所选方案/ }).click();
    await page
      .getByRole("textbox", { name: "向课径提问" })
      .fill("操作系统有什么区别？");
    await page.getByRole("button", { name: "发送问题" }).click();
    await expect(page.locator(".answer-text")).toContainText(
      "611251，必修 3 学分",
    );
    await expect(page.locator(".answer-text")).toContainText(
      "611249，选修 2 学分",
    );
    await page.locator(".citations button").nth(1).click();
    await expect(page.locator(".evidence-panel")).toContainText(
      "第 3 页第 32 行",
    );
    await expect(page.locator(".evidence-panel pre")).toContainText("611249");
    await page.getByRole("button", { name: "关闭原文证据" }).click();
    await page.getByRole("button", { name: "展开完整课程比较" }).click();
    await expect(page.locator(".plan-summary").first()).toContainText("159.5");
    await page.getByRole("button", { name: "下一页" }).click();
    await expect(page.locator(".pagination")).toContainText("第 2 /");
    await page.getByLabel("查找课程").fill("操作系统");
    await expect(page.locator(".comparison-table")).toContainText("611251");
    await expect(page.locator(".comparison-table")).toContainText("611249");
    await page.locator(".scope-button").click();
    await page.getByRole("checkbox", { name: /信息与计算科学/ }).uncheck();
    await page.getByRole("button", { name: /使用所选方案/ }).click();
    await page
      .getByRole("navigation", { name: "工作区" })
      .getByRole("button", { name: "我的修读" })
      .click();
    // Synthetic records on real, pending data. The second course belongs to another plan.
    await page
      .getByLabel("课程记录", { exact: true })
      .fill("611251,通过,3\n611251,通过,3\n611249,通过,2");
    await page.getByRole("button", { name: "核对并保存" }).click();
    await expect(page.locator(".credit-result strong")).toHaveText("3学分");
    await expect(page.locator(".study-result")).toContainText("611249");
    await page.getByRole("button", { name: "带着结果继续提问" }).click();
    await page.getByRole("button", { name: "发送问题" }).click();
    await expect(page.locator(".answer-text")).toContainText(
      "已明确通过 3 学分",
    );
    await expect(page.locator(".answer-text")).toContainText(
      "未提供的课程仍需核实",
    );
    await page.getByRole("button", { name: "退出", exact: true }).click();
    await page.locator(".scope-button").click();
    await expect(
      page.getByRole("checkbox", { name: /演示软件工程/ }),
    ).toBeVisible();
    await expect(
      page.getByRole("checkbox", { name: /华南农业大学/ }),
    ).toHaveCount(0);
  });
}
