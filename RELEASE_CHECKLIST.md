# 发布到 npm + dsh-market 操作清单

仓库：https://github.com/YangZhouDL/dsh-video-compress （Public，已创建）
npm 账号：`dinglei1999`，包名：`dsh-video-compress`
插件源码目录：`E:\Insta_Compress\publish\dsh-video-compress`
已打包文件：`E:\Insta_Compress\publish\dsh-video-compress\dsh-video-compress-1.0.0.tgz`（29 MB）

`package.json` 的 `repository` / `homepage` / `bugs` / `author` 已经填好，不需要再运行 `set-repository.ps1`。

## 1. 推送源码到 GitHub

仓库目前是空的。在装有 git 的终端里执行：

```powershell
cd E:\Insta_Compress\publish\dsh-video-compress
git init
git add -A
git commit -m "Initial release of dsh-video-compress"
git branch -M main
git remote add origin https://github.com/YangZhouDL/dsh-video-compress.git
git push -u origin main
```

注意：`.gitignore` 已忽略 `*.tgz` 和 `node_modules/`，不要提交 tarball（它只作为 Release 附件）。
也可以不用 git：在 GitHub 仓库页面用 **Add file → Upload files** 把除 `.tgz` 外的所有文件（含 `assets/` 子目录）上传，提交到 `main`。

推完后在仓库页面右侧 **About → Topics** 添加 topic：`dsh-plugin`（这是收录检查项，当前还没有）。

## 2. 发布到 npm

```powershell
cd E:\Insta_Compress\publish\dsh-video-compress
npm login
# 用户名：dinglei1999
npm publish --access public
```

发布后确认：

```powershell
npm view dsh-video-compress dist.tarball
npm view dsh-video-compress repository.url
```

`repository.url` 应显示 `https://github.com/YangZhouDL/dsh-video-compress.git`，这样 dsh-market 才会把 npm 包和仓库关联。新包有时几分钟后才可拉取。

## 3. 创建 GitHub Release

1. 仓库页面 Releases → Draft a new release
2. Tag：`v1.0.0`，Title：`v1.0.0`
3. 上传 `dsh-video-compress-1.0.0.tgz` 作为附件
4. Publish release

## 4. 提交收录到 awesome-dsh-plugin

上架 dsh-market 的唯一渠道是向 https://github.com/awesome-dsh-plugin/awesome-dsh-plugin 提 PR，新增一个文件：

```
data/plugins/YangZhouDL__dsh-video-compress.yml
```

文件内容已准备好：`submission/data/plugins/YangZhouDL__dsh-video-compress.yml`。

注意：

- **仓库创建满 1 天后**才能通过自动检查（本仓库创建于 2026-12-19 14:46 北京时间，**2026-12-20 14:46 之后**再提 PR）。
- PR 只能新增这一个 yml 文件，不要手改 README。
- `description.en` 必填、单行、以句号结尾；描述不能夸大。

合并后通常一天内会出现在 dsh-market。

## 5. 验证安装（可选）

```powershell
dsh plugin --profile <profile> add dsh-video-compress@1.0.0
```

新发布版本 24 小时内需要显式写版本号。
