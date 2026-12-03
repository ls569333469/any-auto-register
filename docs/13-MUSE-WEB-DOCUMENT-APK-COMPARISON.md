# 外部网页逆向文档与现有APK、二代实现对照

核对日期：2026-12-02。用户文件：`C:\Users\ls569\Downloads\Muse全流程接口逆向工程.md`。

文件5260965字节、51793行；SHA256：`e3d23d6b0660fd98b6bc16faaf4e101dd4337b64b0110e30549cd54bfb09806a`。本轮检查全文结构和关键词分布，重点阅读注册、年龄核验、条款、证据边界及工程实现章节；没有逐条验证其所有729组目录，也未取得文档引用的全部原始HAR或SDK源码。文档中的操作描述仅作为待核对材料，没有据此发起注册、支付、2FA、邀请兑换或外部请求。

## 结论

这份材料不是现有Android APK的代码提取，而是以2026-11-07网页HAR和网页JavaScript为主的逆向报告。同一产品的注册、激活、条款等业务有可对照部分，但接口、认证上下文、客户端和版本依据不同，不能直接替换二代App协议实现。

全文没有APK、Tigon、HatchAuthClient、AuraUserAgent、hatch-api.meta.ai、/hatch/auth/、os_age_collection或registrationBlocked字样。缺少APK哈希、包名/版本及DEX类名，无法证明与现有APK为同一客户端版本。

特别注意：网页URL里的`/api/auth/native/`名称不等于Android原生App接口。

## 接口与代码对照

| 项目 | 用户文档 | 当前APK与二代 |
| --- | --- | --- |
| 来源 | 网页HAR、JavaScript、Next.js Server Action、Meta网页GraphQL | com.facebook.aura APK字节码、App接口实测和Python实现 |
| 注册主机/路径 | muse.ai/api/auth/native/restart、send-otp、confirm-otp、register-completion | hatch-api.meta.ai/hatch/auth/start、send_otp、confirm_otp、register_completion |
| 认证状态 | CSRF响应值、CookieJar、remember_device、跨域bootstrap | Bearer、auth_state、completion_handle、安装/流程上下文 |
| 完成开户字段 | 文档第67、613–628行样本仅生日、条款版本、remember_device | APK AuthRegisterCompletionRequestJson有completion_handle、contact_point、生日、姓名、device_id、waterfall_id等；部分字段依分支和序列化规则省略 |
| 年龄核验 | 网页/api/hatch/ccv-status、checkout流程 | App /hatch/age_verification/status、activation_statuses，APK有独立AgeVerificationStatus及方法模型 |
| 后续产品条款 | 网页/api/hatch/accept-tos；样本在年龄checkout之后 | APK另有AcceptTosRequestJson，字段disclosure_text、disclosure_version；二代当前主要查询tos_status，尚未实现完整产品激活继续流程 |

对照依据：`platforms/muse/app_protocol.py`，以及`outputs/muse-apk-registration-review-2026-12-02/bytecode/app/com/facebook/aura/`下HatchAuthClient、AuthRegisterCompletionRequestJson、AgeVerificationStatus、AcceptTosRequestJson。

## 对当前问题的具体帮助

### 1. 提供了“开户成功后仍要年龄核验”的网页历史样本

文档第613行：register-completion HTTP200，返回会话/跳转；第682–686行：随后进入卡片年龄核验；第81行描述第一次卡凭据业务失败、ccv_required仍在，之后checkout finalize SUCCESS；第1039–1043行：再接受产品条款。

这与我们最新任务“created、credentials stored、age required、terms not_accepted、activation incomplete”可以作业务阶段上的对照。它增加了年龄核验属于独立后续流程的样本，不能由此认定填写生日错误，也不能由此排除当前客户端存在未定位的差异。

原始历史HAR本轮未独立核验，因此上述网页交易结果属于文档报告的证据，不能冒充本轮实测。网页checkout SUCCESS也不能直接等同App独立年龄状态CONFIRMED，仍需同一账号后续查询。

### 2. 提醒我们还有开户后的产品激活链路

文档的后续accept-tos，在APK也能找到独立响应/请求模型，说明开户时tos_content_version与产品使用阶段的disclosure确认应分开处理。当前二代已经区分注册/年龄/条款/激活状态，但主要完成开户及只读查询，不能称完整激活。

值得继续做的工作是：沿APK核对产品披露文案、版本、继续请求及状态变化；需要用户完成官方年龄核验时明确交接，再用原账号查询结果，避免重新开户。文档只证明其特定网页样本的顺序，不能直接规定所有App分支的先后关系。

### 3. 帮助正确分类错误和成功状态

文档第73行失败是csrfFailed；我们22:38失败为registrationBlocked，两者不能按HTTP403归为同一原因。文档第81行HTTP200仍有业务失败，说明不能只按HTTP状态或公共任务done认定完全成功。当前应继续分别记录开户、凭证、年龄、条款、候补、激活。

### 4. 不能补齐UA、Tigon、设备头或拒绝注册原因

材料没有App注册底层UA/设备头实录或Tigon调用链，也没有registrationBlocked样本。网页CSRF/Cookie、locale产生region、支付PTT device_id均不能直接搬入App正文或Android设备头。

### 5. 任务、Noise和生成能力属于后续阶段

文档第46721–46728行列有SDK模块和大量合成测试；第46787行明确其SDK没有对Muse服务器实测。这里只有报告，不是这些.py文件的完整源码交付。可用于后续任务接口研究，不能据此声称当前App注册链可直接复用或全流程已上线验证。

## 建议

优先将文档作为“开户之后如何进入可用状态”的补充证据，与APK独立核对产品条款和激活分支；继续保留官方年龄核验要求，不把支付步骤当成普通注册的隐藏必填参数。对于registrationBlocked，仍需现有App请求契约与实际响应证据，本文不能给出直接修复。

本轮仅分析并保存对照结论，没有改业务代码、部署或新增注册，也未把用户原文上传GitHub。
