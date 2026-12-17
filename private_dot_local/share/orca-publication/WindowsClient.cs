using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Pipes;
using System.Net;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;

namespace OrcaPublication
{
    internal enum RegistrationFailureStage
    {
        KeyCreation,
        KeyValidation,
        FingerprintSave,
        RegistrationRequest,
        SignatureCreation,
        ProofSubmission,
        BrowserLaunch,
        RegistrationWait,
    }

    internal enum TrialKeyCleanupOutcome
    {
        NotStarted,
        NotCreated,
        KeyRemoved,
        Removed,
        Registered,
        NotRemoved,
        Unknown,
    }

    [Flags]
    internal enum TrialKeyAttributeFailures
    {
        None = 0,
        KeyName = 1,
        Provider = 2,
        AlgorithmGroup = 4,
        PublicBlob = 8,
        CurveName = 16,
        KeyUsage = 32,
        ExportPolicy = 64,
        Ephemeral = 128,
        MachineKey = 256,
    }

    internal sealed class TrialKeyValidationException : InvalidOperationException
    {
        internal TrialKeyAttributeFailures Failures { get; private set; }

        internal TrialKeyValidationException(TrialKeyAttributeFailures failures)
            : base("専用試験鍵の属性条件に一致しません。")
        {
            Failures = failures;
        }
    }

    internal static class TestFingerprintRecord
    {
        private const string FileNamePrefix = "OrcaPublicationTest714717724.";
        private const string FileNameSuffix = ".sha256";

        private static string FileName(string sessionName)
        {
            if (String.IsNullOrEmpty(sessionName)
                || !System.Text.RegularExpressions.Regex.IsMatch(
                    sessionName, "\\Aorca-publication-test\\.[A-Za-z0-9]{6}\\z"))
                throw new InvalidOperationException("専用試験 session を確認できません。");
            return FileNamePrefix + sessionName + FileNameSuffix;
        }

        private static string PathFor(string localAppData, string sessionName)
        {
            if (String.IsNullOrWhiteSpace(localAppData) || !Directory.Exists(localAppData))
                throw new InvalidOperationException("Windows 利用者の専用試験領域を確認できません。");
            var root = Path.GetFullPath(localAppData);
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidOperationException("Windows 利用者の専用試験領域を確認できません。");
            var identity = WindowsIdentity.GetCurrent().User;
            if (identity == null
                || !identity.Equals(Directory.GetAccessControl(root)
                    .GetOwner(typeof(SecurityIdentifier))))
                throw new InvalidOperationException("Windows 利用者の専用試験領域を確認できません。");
            return Path.Combine(root, FileName(sessionName));
        }

        private static string CurrentPath(string sessionName)
        {
            return PathFor(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                sessionName);
        }

        private static void EnsureAbsent(string localAppData, string sessionName)
        {
            var path = PathFor(localAppData, sessionName);
            if (File.Exists(path) || Directory.Exists(path))
                throw new IOException("この専用試験 session の fingerprint record が既にあります。");
            try
            {
                File.GetAttributes(path);
                throw new IOException("この専用試験 session の fingerprint record が既にあります。");
            }
            catch (FileNotFoundException) { }
            catch (DirectoryNotFoundException) { }
        }

        internal static void EnsureCurrentAbsent(string sessionName)
        {
            EnsureAbsent(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                sessionName);
        }

        internal static void CreateNew(string localAppData, string sessionName, string fingerprint)
        {
            if (String.IsNullOrEmpty(fingerprint)
                || !System.Text.RegularExpressions.Regex.IsMatch(fingerprint, "\\A[0-9a-f]{64}\\z"))
                throw new InvalidOperationException("Windows key fingerprint を確認できません。");
            var path = PathFor(localAppData, sessionName);
            var bytes = Encoding.ASCII.GetBytes(fingerprint);
            bool created = false;
            try
            {
                using (var stream = new FileStream(
                    path, FileMode.CreateNew, FileAccess.Write, FileShare.None, 64,
                    FileOptions.WriteThrough))
                {
                    created = true;
                    stream.Write(bytes, 0, bytes.Length);
                    stream.Flush(true);
                }
                VerifyOwner(path);
            }
            catch
            {
                if (created) TryDeleteIncomplete(path, fingerprint);
                throw;
            }
        }

        internal static string Read(string localAppData, string sessionName)
        {
            var path = PathFor(localAppData, sessionName);
            var attributes = File.GetAttributes(path);
            if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
                throw new InvalidOperationException("Windows key fingerprint record を確認できません。");
            VerifyOwner(path);
            using (var stream = new FileStream(
                path, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (stream.Length != 64)
                    throw new InvalidOperationException("Windows key fingerprint record を確認できません。");
                var bytes = new byte[64];
                var offset = 0;
                while (offset < bytes.Length)
                {
                    var read = stream.Read(bytes, offset, bytes.Length - offset);
                    if (read == 0)
                        throw new InvalidOperationException("Windows key fingerprint record を確認できません。");
                    offset += read;
                }
                var fingerprint = Encoding.ASCII.GetString(bytes);
                if (!System.Text.RegularExpressions.Regex.IsMatch(fingerprint, "\\A[0-9a-f]{64}\\z"))
                    throw new InvalidOperationException("Windows key fingerprint record を確認できません。");
                return fingerprint;
            }
        }

        internal static void Verify(string localAppData, string sessionName, string expectedFingerprint)
        {
            if (!String.Equals(Read(localAppData, sessionName), expectedFingerprint, StringComparison.Ordinal))
                throw new InvalidOperationException("Windows key fingerprint record が一致しません。");
        }

        internal static void VerifyCurrent(string sessionName, string expectedFingerprint)
        {
            Verify(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                sessionName, expectedFingerprint);
        }

        internal static void Delete(string localAppData, string sessionName, string expectedFingerprint)
        {
            Verify(localAppData, sessionName, expectedFingerprint);
            var path = PathFor(localAppData, sessionName);
            File.Delete(path);
            if (File.Exists(path) || Directory.Exists(path))
                throw new IOException("Windows key fingerprint record を削除できません。");
        }

        internal static void DeleteCurrent(string sessionName, string expectedFingerprint)
        {
            Delete(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                sessionName, expectedFingerprint);
        }

        private static void VerifyOwner(string path)
        {
            var identity = WindowsIdentity.GetCurrent().User;
            if (identity == null
                || !identity.Equals(File.GetAccessControl(path)
                    .GetOwner(typeof(SecurityIdentifier))))
                throw new InvalidOperationException("Windows key fingerprint record の利用者が一致しません。");
        }

        private static void TryDeleteIncomplete(string path, string fingerprint)
        {
            try
            {
                var attributes = File.GetAttributes(path);
                if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
                    return;
                VerifyOwner(path);
                var partial = File.ReadAllText(path, Encoding.ASCII);
                if (partial.Length <= fingerprint.Length
                    && fingerprint.StartsWith(partial, StringComparison.Ordinal))
                    File.Delete(path);
            }
            catch { }
        }
    }

    public sealed class PublicationForm : Form
    {
        internal const string ExpiredState = "expired";
        private const string KeyName = "OrcaPublicationTest714717724";
        private const string KeyUserHashPrefix = "orca-publication-user-v1|";
        private static readonly CngProvider PlatformProvider = new CngProvider("Microsoft Platform Crypto Provider");

        private string origin;
        private string candidateId;
        private readonly string peerExecutable;
        private readonly JavaScriptSerializer json;
        private readonly Label stateLabel;
        private readonly TextBox candidateBox;
        private readonly Button registerButton;
        private readonly Button approveButton;
        private readonly Button signatureBoundaryButton;
        private readonly Button cancelButton;
        private readonly bool fixedDemoTest;
        private readonly string testSessionName;
        private readonly Action<string> browserLauncher;

        private string fingerprint;
        private string userHash;
        private string registeredKeyHash;
        private string registeredId;
        private string registrationKeyHash;
        private string lastApprovalSignatureMessage;
        private string registrationAttempt;
        private string approvalRequest;
        private string preflightCode;
        private bool registered;
        private bool windowsKeyReady;
        private bool busy;
        private bool createdKeyForRegistration;
        private bool canReuseRegisteredKey;
        private bool approvalConfirmed;
        private bool partialSend;
        private bool sendEnabled;
        private bool preflightOpened;
        private bool preflightAccessSeen;
        private bool preflightConfirmed;
        private bool testKeyCreationAttempted;
        private TrialKeyCleanupOutcome trialKeyCleanupOutcome = TrialKeyCleanupOutcome.NotStarted;
        private RegistrationFailureStage registrationFailureStage;
        private object[] remainingOperations = new object[0];
        private byte[] windowsKeyAuthorization;
        private byte[] registeredPublicBlob;

        public PublicationForm(
            string serviceOrigin, string candidateId, string peerPath,
            bool fixedDemoTest = false, string testSessionName = null,
            Action<string> browserLauncher = null)
        {
            origin = serviceOrigin.TrimEnd('/');
            this.candidateId = candidateId;
            peerExecutable = peerPath;
            this.fixedDemoTest = fixedDemoTest;
            this.testSessionName = testSessionName;
            this.browserLauncher = browserLauncher;
            if (fixedDemoTest
                && (candidateId != "demo-0096"
                    || String.IsNullOrEmpty(testSessionName)
                    || !System.Text.RegularExpressions.Regex.IsMatch(
                        testSessionName, "\\Aorca-publication-test\\.[A-Za-z0-9]{6}\\z")))
                throw new InvalidOperationException("固定 demo の専用試験 session を確認できません。");
            json = new JavaScriptSerializer { MaxJsonLength = 2 * 1024 * 1024 };
            Text = "Orca 公開候補の本人確認";
            MinimumSize = new Size(760, 620);
            Size = new Size(980, 820);
            StartPosition = FormStartPosition.CenterScreen;

            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 4,
                Padding = new Padding(14),
            };
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));

            var heading = new Label
            {
                AutoSize = true,
                Dock = DockStyle.Fill,
                Font = new Font(Font, FontStyle.Bold),
                Text = "固定の demo-0096 は表示確認専用で、GitHub や他の外部送信先には送信しません。動的候補は本人が確認して確定した場合だけ、ローカルのダミー受信先へ送信します。",
                Padding = new Padding(0, 0, 0, 10),
            };
            layout.Controls.Add(heading, 0, 0);

            candidateBox = new TextBox
            {
                Dock = DockStyle.Fill,
                Multiline = true,
                ReadOnly = true,
                ScrollBars = ScrollBars.Both,
                WordWrap = false,
                Font = new Font(FontFamily.GenericMonospace, 10),
                HideSelection = false,
            };
            layout.Controls.Add(candidateBox, 0, 1);

            stateLabel = new Label
            {
                AutoSize = true,
                Dock = DockStyle.Fill,
                Padding = new Padding(0, 10, 0, 10),
                Text = "WSL2 の確認サービスに接続しています。",
            };
            layout.Controls.Add(stateLabel, 0, 2);

            var buttons = new FlowLayoutPanel
            {
                AutoSize = true,
                Dock = DockStyle.Fill,
                FlowDirection = FlowDirection.LeftToRight,
            };
            registerButton = new Button
            {
                AutoSize = true,
                Enabled = false,
                Text = fixedDemoTest ? "ブラウザー接続を確認" : "この Windows 利用者を登録",
            };
            approveButton = new Button { AutoSize = true, Enabled = false, Text = "候補を確認" };
            signatureBoundaryButton = new Button { AutoSize = true, Enabled = false, Text = "別アプリの署名を試す" };
            cancelButton = new Button { AutoSize = true, Text = "中止", Enabled = false };
            buttons.Controls.Add(registerButton);
            buttons.Controls.Add(approveButton);
            buttons.Controls.Add(signatureBoundaryButton);
            buttons.Controls.Add(cancelButton);
            layout.Controls.Add(buttons, 0, 3);
            Controls.Add(layout);

            registerButton.Click += async delegate { await RegisterAsync(); };
            approveButton.Click += async delegate { await ApproveAsync(); };
            signatureBoundaryButton.Click += async delegate { await RunSignatureBoundaryAsync(); };
            cancelButton.Click += async delegate { await CancelAsync(); };
            FormClosing += OnFormClosing;
            Shown += async delegate
            {
                await LoadCandidateAsync(candidateId);
                Program.StartHandoffListener(this);
            };
        }

        private string Api(string path)
        {
            return origin + path;
        }

        internal bool OpenPreflightPage(
            Dictionary<string, object> start, Action<string> openBrowser)
        {
            if (!fixedDemoTest || start == null || openBrowser == null
                || testKeyCreationAttempted)
                return false;
            var code = ObjectString(start, "code");
            if (!System.Text.RegularExpressions.Regex.IsMatch(
                code ?? "", "\\A[A-HJ-NP-Z2-9]{6}\\z"))
                return false;
            openBrowser(new Uri(Api("/preflight")).AbsoluteUri);
            preflightCode = code;
            preflightOpened = true;
            preflightAccessSeen = false;
            preflightConfirmed = false;
            RefreshButtons();
            return true;
        }

        internal bool AcceptPreflightStatus(Dictionary<string, object> status)
        {
            if (!fixedDemoTest || !preflightOpened || status == null
                || !ObjectBoolean(status, "seen")
                || !String.Equals(ObjectString(status, "code"), preflightCode, StringComparison.Ordinal))
            {
                preflightAccessSeen = false;
                RefreshButtons();
                return false;
            }
            preflightAccessSeen = true;
            RefreshButtons();
            return true;
        }

        internal bool ConfirmTestPreflight(bool accepted)
        {
            if (!fixedDemoTest || !preflightAccessSeen || !accepted
                || testKeyCreationAttempted)
                return false;
            preflightConfirmed = true;
            testKeyCreationAttempted = true;
            trialKeyCleanupOutcome = TrialKeyCleanupOutcome.NotStarted;
            RefreshButtons();
            return true;
        }

        internal bool CanBeginTestRegistration()
        {
            return !fixedDemoTest || (preflightConfirmed && testKeyCreationAttempted);
        }

        private async Task BeginPreflightAsync()
        {
            busy = true;
            preflightOpened = false;
            preflightAccessSeen = false;
            preflightConfirmed = false;
            preflightCode = null;
            RefreshButtons();
            SetStatus("ブラウザー接続を確認しています。試験 key はまだ作成しません。");
            try
            {
                var start = await OnWorker(() => PostJson("/api/preflight/start", new { }));
                var launcher = browserLauncher ?? new Action<string>(OpenBrowser);
                if (!OpenPreflightPage(start, launcher))
                    throw new InvalidOperationException("preflight start rejected");
                SetStatus("ブラウザーの照合コードと WSL2 アクセス記録を確認しています。");
                if (!await WaitForPreflightAsync(preflightCode))
                    throw new InvalidOperationException("preflight access was not recorded");
                SetStatus(
                    "接続確認に成功しました。ブラウザーと同じ照合コード（" + preflightCode
                    + "）を確認してから、次のボタンで登録を開始してください。");
            }
            catch (Exception)
            {
                preflightOpened = false;
                preflightAccessSeen = false;
                preflightConfirmed = false;
                preflightCode = null;
                SetStatus("ブラウザーから同じ WSL2 確認サービスへの接続を確認できません。試験 key は作成していません。");
            }
            finally
            {
                busy = false;
                RefreshButtons();
            }
        }

        private async Task<bool> WaitForPreflightAsync(string expectedCode)
        {
            var deadline = DateTime.UtcNow.AddSeconds(30);
            while (DateTime.UtcNow < deadline)
            {
                try
                {
                    var status = await OnWorker(() => GetJson("/api/preflight/status"));
                    if (!String.Equals(ObjectString(status, "code"), expectedCode, StringComparison.Ordinal))
                        return false;
                    if (AcceptPreflightStatus(status)) return true;
                }
                catch (WebException) { }
                await Task.Delay(500);
            }
            return false;
        }

        private HttpWebRequest CreateApiRequest(string path, string method)
        {
            Uri service;
            if (!Uri.TryCreate(origin, UriKind.Absolute, out service)
                || service.Scheme != Uri.UriSchemeHttp
                || !String.Equals(service.Host, "localhost", StringComparison.OrdinalIgnoreCase)
                || !String.IsNullOrEmpty(service.UserInfo)
                || service.AbsolutePath != "/"
                || !String.IsNullOrEmpty(service.Query)
                || !String.IsNullOrEmpty(service.Fragment)
                || service.Port < 1
                || !System.Text.RegularExpressions.Regex.IsMatch(
                    path ?? "", "\\A/api/[A-Za-z0-9/_-]+\\z")
                || path.Contains("//")
                || (method != "GET" && method != "POST"))
                throw new InvalidOperationException("WSL2 の確認サービスを確認できません。");

            var address = new UriBuilder(Uri.UriSchemeHttp, "127.0.0.1", service.Port, path).Uri;
            var request = (HttpWebRequest)WebRequest.Create(address);
            request.Method = method;
            request.Host = service.Host + ":"
                + service.Port.ToString(System.Globalization.CultureInfo.InvariantCulture);
            request.AllowAutoRedirect = false;
            request.Proxy = null;
            request.Timeout = method == "GET" ? 5000 : 10000;
            request.ReadWriteTimeout = request.Timeout;
            if (method == "POST")
                request.Headers["Origin"] = origin;
            return request;
        }

        private Dictionary<string, object> GetJson(string path)
        {
            var request = CreateApiRequest(path, "GET");
            return ReadJsonResponse((HttpWebResponse)request.GetResponse());
        }

        private Dictionary<string, object> ReadJsonResponse(HttpWebResponse response)
        {
            using (response)
            using (var reader = new System.IO.StreamReader(response.GetResponseStream(), Encoding.UTF8))
            {
                if ((int)response.StatusCode >= 300 && (int)response.StatusCode < 400)
                    throw new InvalidOperationException("HTTP redirect was rejected.");
                var value = json.Deserialize<Dictionary<string, object>>(reader.ReadToEnd());
                if (value == null) throw new InvalidOperationException("応答形式を確認できません。");
                return value;
            }
        }

        private Dictionary<string, object> PostJson(string path, object body)
        {
            var bytes = Encoding.UTF8.GetBytes(json.Serialize(body));
            var request = CreateApiRequest(path, "POST");
            request.ContentType = "application/json; charset=utf-8";
            request.ContentLength = bytes.Length;
            using (var stream = request.GetRequestStream()) stream.Write(bytes, 0, bytes.Length);
            return ReadJsonResponse((HttpWebResponse)request.GetResponse());
        }

        private async Task<T> OnWorker<T>(Func<T> operation)
        {
            return await Task.Run(operation);
        }

        private async Task LoadCandidateAsync(string candidateId)
        {
            await SwitchCandidateAsync(candidateId);
        }

        internal async Task<bool> SwitchCandidateAsync(string candidateId)
        {
            if (busy || !System.Text.RegularExpressions.Regex.IsMatch(
                candidateId ?? "", "\\A(?:[0-9a-f]{64}|demo-0096)\\z"))
            {
                SetStatus("処理中のため候補を切り替えられません。処理終了後にもう一度開いてください。");
                return false;
            }
            busy = true;
            this.candidateId = candidateId;
            fingerprint = null;
            partialSend = false;
            approvalConfirmed = false;
            approvalRequest = null;
            lastApprovalSignatureMessage = null;
            candidateBox.Clear();
            SetStatus("元の WSL2 確認サービスで候補を再照合しています。");
            RefreshButtons();
            var stage = "候補の取得";
            try
            {
                var response = await OnWorker(() => GetJson("/api/candidates/" + candidateId));
                stage = "候補の形式確認";
                DisplayCandidate(response);
                stage = "Windows 利用者の照合";
                userHash = CurrentWindowsUserHash();
                stage = "Windows 登録状態の取得";
                var status = await OnWorker(() => GetJson("/api/registration/status"));
                registered = ObjectBoolean(status, "registered");
                if (registered)
                {
                    registeredId = ObjectString(status, "registration_id");
                    registeredKeyHash = ObjectString(status, "windows_public_key_hash");
                    stage = "登録済み Windows key の照合";
                    windowsKeyReady = windowsKeyAuthorization != null
                        && userHash == ObjectString(status, "windows_user_hash")
                        && await OnWorker(() => LocalWindowsKeyMatches(registeredKeyHash));
                    if (windowsKeyReady)
                    {
                        canReuseRegisteredKey = true;
                        SetStatus("この Windows 利用者の登録があります。表示中の未完了操作を確認後、必要なときだけ本人確認を開始できます。");
                    }
                    else if (windowsKeyAuthorization == null)
                        SetStatus("登録済みの試験鍵はありますが、このプロセスは認証値を保持していません。署名は行わず、同じ試験 session 内で続行してください。");
                    else
                        SetStatus("このサービスには登録がありますが、この Windows 利用者の key と一致しません。本人確認を開始できません。");
                }
                else
                {
                    windowsKeyReady = false;
                    SetStatus("未登録です。登録ボタンを押すまで Windows key もパスキーも作成・起動しません。");
                }
                RefreshButtons();
                return true;
            }
            catch (Exception)
            {
                fingerprint = null;
                candidateBox.Clear();
                SetStatus(stage + "に失敗しました。WSL2 の確認サービスと Windows key を確認してください。");
                return false;
            }
            finally
            {
                busy = false;
                RefreshButtons();
            }
        }

        private void DisplayCandidate(Dictionary<string, object> response)
        {
            var canonical = (string)response["canonical_candidate"];
            fingerprint = (string)response["fingerprint"];
            var computed = Hex(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(canonical)));
            if (!String.Equals(computed, fingerprint, StringComparison.Ordinal))
                throw new InvalidOperationException("候補の指紋が一致しません。");

            var candidate = json.DeserializeObject(canonical);
            var candidateFields = candidate as Dictionary<string, object>;
            if (candidateFields == null || ObjectString(candidateFields, "id") != candidateId)
                throw new InvalidOperationException("要求した候補と表示内容が一致しません。");
            var operationList = response["remaining_operations"] as IList;
            if (operationList == null)
                throw new InvalidOperationException("未完了操作を確認できません。");
            remainingOperations = new object[operationList.Count];
            operationList.CopyTo(remainingOperations, 0);
            sendEnabled = candidateFields != null
                && candidateFields.ContainsKey("operation")
                && (ObjectString(candidateFields, "operation") == "create"
                    || ObjectString(candidateFields, "operation") == "update")
                && remainingOperations.Length > 0;
            approveButton.Text = sendEnabled
                ? (remainingOperations.Length == 2
                    ? "候補を確認してダミー送信"
                    : "残りの操作を確認してダミー送信")
                : "候補を確認して本人確認";
            candidateBox.Text = PrettyJson(new Dictionary<string, object>
            {
                { "candidate", candidate },
                { "remaining_operations", remainingOperations },
            }, 0);
        }

        private async Task RegisterAsync()
        {
            if (busy || fingerprint == null || (registered && !windowsKeyReady)) return;
            if (fixedDemoTest)
            {
                if (testKeyCreationAttempted) return;
                if (!preflightAccessSeen)
                {
                    await BeginPreflightAsync();
                    return;
                }
                busy = true;
                RefreshButtons();
                bool preflightStillValid = false;
                try
                {
                    var status = await OnWorker(() => GetJson("/api/preflight/status"));
                    preflightStillValid = AcceptPreflightStatus(status);
                }
                catch (Exception) { }
                finally
                {
                    busy = false;
                    RefreshButtons();
                }
                if (!preflightStillValid)
                {
                    SetStatus("ブラウザー接続の記録を再確認できません。試験 key は作成していません。");
                    return;
                }
                var preflightAnswer = MessageBox.Show(
                    this,
                    "ブラウザーに表示された照合コードが「" + preflightCode
                        + "」と一致することを確認しましたか？\n\nYes を選ぶと、この固定 demo 専用の試験 key を1個だけ作成し、登録要求を開始します。No の場合は key を作成しません。",
                    "ブラウザー接続後の試験登録",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question,
                    MessageBoxDefaultButton.Button2);
                if (!ConfirmTestPreflight(preflightAnswer == DialogResult.Yes)) return;
            }
            bool renewing = registered;
            bool reuseExistingKey = canReuseRegisteredKey;
            if (!fixedDemoTest)
            {
                var answer = MessageBox.Show(
                    this,
                    renewing
                        ? "現在の登録と未使用の本人確認要求を無効にし、この Windows key のままパスキー登録をやり直します。Windows key は削除も追加作成もしません。\n\n登録を更新しますか？"
                        : reuseExistingKey
                            ? "このアプリが保持する既存 Windows key を使ってパスキー登録を再開します。新しい Windows key は作成しません。\n\n続けますか？"
                            : "この Windows 利用者用の CNG 署名鍵を登録します。続いてブラウザーでパスキー登録を開始できます。\n\n登録操作を続けますか？",
                    renewing ? "パスキー登録の更新" : "Windows 利用者の登録",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question,
                    MessageBoxDefaultButton.Button2);
                if (answer != DialogResult.Yes) return;
            }

            busy = true;
            registrationAttempt = null;
            createdKeyForRegistration = false;
            registrationFailureStage = RegistrationFailureStage.KeyCreation;
            RefreshButtons();
            SetStatus("登録要求を準備しています。ブラウザーの登録操作は別途ボタンを押すまで始まりません。");
            string failureStage = "登録要求の準備";
            Exception failure = null;
            try
            {
                try
                {
                    var authorization = windowsKeyAuthorization;
                    if (renewing)
                    {
                        var revocation = await OnWorker(() => BuildRegistrationRevocation(authorization));
                        await OnWorker(() => PostJson("/api/registration/revoke", revocation));
                        registered = false;
                        registeredId = null;
                        registeredKeyHash = null;
                        windowsKeyReady = false;
                        registeredPublicBlob = null;
                    }
                    var setup = await OnWorker(() => BeginRegistration(reuseExistingKey));
                    registrationAttempt = setup.Item1;
                    createdKeyForRegistration = setup.Item2;
                    if (fixedDemoTest && createdKeyForRegistration)
                        trialKeyCleanupOutcome = TrialKeyCleanupOutcome.NotRemoved;
                    registrationKeyHash = setup.Item4;
                    windowsKeyAuthorization = setup.Item5;
                    registeredPublicBlob = setup.Item6;
                    registrationFailureStage = RegistrationFailureStage.BrowserLaunch;
                    failureStage = "ブラウザー起動";
                    (browserLauncher ?? new Action<string>(OpenBrowser))(
                        new Uri(Api((string)setup.Item3["registration_url"])).AbsoluteUri);
                    SetStatus("ブラウザーで「パスキー登録を開始」を押してください。スマートフォンを優先して選べます。");
                    registrationFailureStage = RegistrationFailureStage.RegistrationWait;
                    var state = await WaitForRegistrationAsync(registrationAttempt);
                    if (state == "registered")
                    {
                        registered = true;
                        createdKeyForRegistration = false;
                        var status = await OnWorker(() => GetJson("/api/registration/status"));
                        registeredId = ObjectString(status, "registration_id");
                        registeredKeyHash = ObjectString(status, "windows_public_key_hash");
                        windowsKeyReady = windowsKeyAuthorization != null
                            && userHash == ObjectString(status, "windows_user_hash")
                            && registrationKeyHash == registeredKeyHash;
                        canReuseRegisteredKey = windowsKeyReady;
                        if (fixedDemoTest)
                            trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Registered;
                        SetStatus("登録が完了しました。候補の送信は行っていません。");
                    }
                    else
                    {
                        await CleanupNewKeyAsync();
                        if (!registered)
                        {
                            SetStatus(fixedDemoTest
                                ? "登録は完了していません（" + DisplayState(state) + "）。"
                                    + TrialKeyCleanupMessage(trialKeyCleanupOutcome)
                                : "登録は完了していません（" + DisplayState(state) + "）。確認できた場合は新規の未登録 Windows key を削除しました。");
                        }
                    }
                }
                catch (Exception error) { failure = error; }
                if (failure != null)
                {
                    if (registrationAttempt != null)
                    {
                        try { await OnWorker(() => PostJson("/api/registration/" + registrationAttempt + "/cancel", new { })); }
                        catch { }
                    }
                    await CleanupNewKeyAsync();
                    if (fixedDemoTest)
                        SetStatus(FormatRegistrationFailure(
                            registrationFailureStage, failure, trialKeyCleanupOutcome));
                    else if (registered)
                        SetStatus("登録済みの Windows key を保持しました。WSL2 の状態を確認してください。");
                    else if (canReuseRegisteredKey)
                        SetStatus("登録を完了できませんでした。既存 Windows key は保持しています。同じアプリ内で再試行できます。");
                    else
                        SetStatus(failureStage + "に失敗しました。WSL2 の確認サービスと登録状態を確認してください。");
                }
            }
            finally
            {
                registrationAttempt = null;
                busy = false;
                RefreshButtons();
            }
        }

        private Dictionary<string, object> BuildRegistrationRevocation(byte[] authorization)
        {
            var status = GetJson("/api/registration/status");
            if (!ObjectBoolean(status, "registered")
                || ObjectString(status, "registration_id") != registeredId
                || ObjectString(status, "windows_user_hash") != userHash
                || ObjectString(status, "windows_public_key_hash") != registeredKeyHash)
                throw new InvalidOperationException("現在の Windows 登録が一致しません。");

            var message = "orca-registration-revoke-v1|" + registeredId + "|"
                + userHash + "|" + registeredKeyHash;
            using (var key = OpenRegisteredKey(authorization))
            using (var signer = new ECDsaCng(key))
            {
                signer.HashAlgorithm = CngAlgorithm.Sha256;
                return new Dictionary<string, object>
                {
                    { "registration_id", registeredId },
                    { "windows_user_hash", userHash },
                    { "windows_public_key_hash", registeredKeyHash },
                    { "signature", Convert.ToBase64String(signer.SignData(Encoding.ASCII.GetBytes(message))) },
                };
            }
        }

        private Tuple<string, bool, Dictionary<string, object>, string, byte[], byte[]> BeginRegistration(bool reuseExistingKey)
        {
            registrationFailureStage = RegistrationFailureStage.KeyCreation;
            if (fixedDemoTest && !CanBeginTestRegistration())
                throw new InvalidOperationException("ブラウザー接続確認を完了していません。");
            if (fixedDemoTest && reuseExistingKey)
                throw new InvalidOperationException("固定 demo の試験では既存 key を再利用しません。");
            bool created = !reuseExistingKey;
            if (fixedDemoTest && created)
            {
                registrationFailureStage = RegistrationFailureStage.FingerprintSave;
                TestFingerprintRecord.EnsureCurrentAbsent(testSessionName);
            }
            registrationFailureStage = RegistrationFailureStage.KeyCreation;
            if (!reuseExistingKey && CngKey.Exists(KeyName, PlatformProvider))
                throw new InvalidOperationException("専用試験 key が既にあります。既存 key は開かずに停止しました。");
            var authorization = reuseExistingKey ? windowsKeyAuthorization : new byte[20];
            if (authorization == null || authorization.Length != 20)
                throw new InvalidOperationException("既存 Windows key の認証値を保持していません。");
            if (!reuseExistingKey)
                using (var random = RandomNumberGenerator.Create()) random.GetBytes(authorization);

            CngKey key;
            try
            {
                registrationFailureStage = RegistrationFailureStage.KeyCreation;
                key = reuseExistingKey
                    ? OpenRegisteredKey(authorization)
                    : CreateWindowsKey(authorization);
            }
            catch
            {
                if (created)
                {
                    try
                    {
                        trialKeyCleanupOutcome = CngKey.Exists(KeyName, PlatformProvider)
                            ? TrialKeyCleanupOutcome.Unknown
                            : TrialKeyCleanupOutcome.NotCreated;
                    }
                    catch { trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Unknown; }
                    Array.Clear(authorization, 0, authorization.Length);
                }
                throw;
            }
            if (fixedDemoTest) trialKeyCleanupOutcome = TrialKeyCleanupOutcome.NotRemoved;
            string attempt = null;
            string keyHash = null;
            bool cleanupAttempted = false;
            try
            {
                using (key)
                {
                    byte[] publicBlob = null;
                    registrationFailureStage = RegistrationFailureStage.KeyValidation;
                    try
                    {
                        publicBlob = key.Export(CngKeyBlobFormat.EccPublicBlob);
                        using (var digest = SHA256.Create())
                            keyHash = Hex(digest.ComputeHash(publicBlob));
                        if (fixedDemoTest) ValidateTrialKey(key, publicBlob);
                        if (reuseExistingKey
                            && !String.Equals(keyHash, registrationKeyHash, StringComparison.Ordinal))
                            throw new InvalidOperationException("既存 Windows key の fingerprint が一致しません。");
                        if (fixedDemoTest)
                        {
                            registrationFailureStage = RegistrationFailureStage.FingerprintSave;
                            TestFingerprintRecord.CreateNew(
                                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                testSessionName, keyHash);
                        }
                    }
                    catch
                    {
                        if (fixedDemoTest && created)
                        {
                            cleanupAttempted = true;
                            try
                            {
                                DeleteCreatedWindowsKey(key, keyHash);
                                trialKeyCleanupOutcome = TrialKeyCleanupOutcome.KeyRemoved;
                            }
                            catch { trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Unknown; }
                            throw;
                        }
                    }
                    registrationFailureStage = RegistrationFailureStage.SignatureCreation;
                    using (var signer = new ECDsaCng(key))
                    {
                        signer.HashAlgorithm = CngAlgorithm.Sha256;
                        registrationFailureStage = RegistrationFailureStage.RegistrationRequest;
                        var start = PostJson("/api/registration/start", new
                        {
                            key_name = KeyName,
                            windows_user_hash = userHash,
                            windows_public_key = Convert.ToBase64String(publicBlob),
                        });
                        attempt = ObjectString(start, "attempt_id");
                        var signatureMessage = ObjectString(start, "signature_message");
                        registrationFailureStage = RegistrationFailureStage.SignatureCreation;
                        var signature = signer.SignData(Encoding.ASCII.GetBytes(signatureMessage));
                        registrationFailureStage = RegistrationFailureStage.ProofSubmission;
                        var result = PostJson("/api/registration/" + attempt + "/proof", new
                        {
                            signature = Convert.ToBase64String(signature),
                        });
                        return Tuple.Create(attempt, created, result, keyHash, authorization, publicBlob);
                    }
                }
            }
            catch (Exception)
            {
                if (attempt != null)
                {
                    try { PostJson("/api/registration/" + attempt + "/cancel", new { }); }
                    catch { }
                }
                if (created && keyHash != null && !cleanupAttempted)
                {
                    try
                    {
                        var status = GetJson("/api/registration/status");
                        if (ObjectBoolean(status, "registered"))
                        {
                            trialKeyCleanupOutcome = String.Equals(
                                ObjectString(status, "windows_public_key_hash"),
                                keyHash, StringComparison.Ordinal)
                                ? TrialKeyCleanupOutcome.Registered
                                : TrialKeyCleanupOutcome.NotRemoved;
                        }
                        else
                        {
                            DeleteWindowsKey(keyHash);
                            trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Removed;
                        }
                    }
                    catch { trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Unknown; }
                }
                else if (created && keyHash == null && !cleanupAttempted)
                    trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Unknown;
                if (created) Array.Clear(authorization, 0, authorization.Length);
                throw;
            }
        }

        private async Task<string> WaitForRegistrationAsync(string attempt)
        {
            var deadline = DateTime.UtcNow.AddSeconds(180);
            while (DateTime.UtcNow < deadline)
            {
                await Task.Delay(1000);
                try
                {
                    var response = await OnWorker(() => GetJson("/api/registration/" + attempt));
                    var state = ObjectString(response, "state");
                    if (state == "registered" || IsTerminal(state)) return state;
                }
                catch (WebException) { }
            }
            try { await OnWorker(() => PostJson("/api/registration/" + attempt + "/cancel", new { })); }
            catch { }
            return ExpiredState;
        }

        private async Task ApproveAsync()
        {
            if (busy || !registered || !windowsKeyReady || windowsKeyAuthorization == null || fingerprint == null) return;
            var answer = MessageBox.Show(
                this,
                sendEnabled
                    ? "表示中の送信先、全コミットと差分、PR 本文、未完了の操作を確認してください。続行すると、この候補に Windows key で署名し、続いてパスキーで本人確認します。認証に成功した場合だけ、残りの操作（" + FormatRemainingOperations() + "）をローカルのダミー受信先へ送ります。GitHub には書き込みません。\n\nこの内容をダミー受信先へ送りますか？"
                    : "表示中の固定候補を確認してください。続行すると、この候補に Windows key で署名し、続いてパスキーで本人確認します。この専用試験候補は送信しません。\n\n本人確認を続けますか？",
                sendEnabled ? "この内容でダミー送信" : "固定候補の本人確認",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning,
                MessageBoxDefaultButton.Button2);
            if (answer != DialogResult.Yes) return;

            busy = true;
            approvalRequest = null;
            approvalConfirmed = false;
            lastApprovalSignatureMessage = null;
            RefreshButtons();
            SetStatus("確認した固定候補の本人確認を準備しています。");
            Exception failure = null;
            try
            {
                try
                {
                    var authorization = windowsKeyAuthorization;
                    var result = await OnWorker(() => BeginApproval(authorization));
                    approvalRequest = result.Item1;
                    lastApprovalSignatureMessage = result.Item3;
                    OpenBrowser(new Uri(Api((string)result.Item2["authorization_url"])).AbsoluteUri);
                    SetStatus("ブラウザーで「本人確認を開始」を押してください。認証器はその操作後に起動します。");
                    var state = await WaitForApprovalAsync(approvalRequest);
                    if (state == "awaiting_windows_confirmation")
                    {
                        var confirmation = await OnWorker(
                            () => FinalizeApproval(authorization, approvalRequest)
                        );
                        state = ObjectString(confirmation, "state");
                    }
                    if (state == "sent")
                    {
                        approvalConfirmed = true;
                        var deliveryResult = await OnWorker(() => GetJson("/api/results/" + candidateId));
                        DisplayCandidate(await OnWorker(() => GetJson("/api/candidates/" + candidateId)));
                        partialSend = true;
                        SetStatus("本人確認とダミー送信が完了しました。GitHub には書き込んでいません。\r\n" + PrettyJson(deliveryResult, 0));
                    }
                    else if (state == "confirmed")
                    {
                        approvalConfirmed = true;
                        SetStatus("本人確認が完了しました。この固定の専用試験候補は送信していません。");
                    }
                    else if (state == "partial")
                    {
                        partialSend = true;
                        var partialResult = await OnWorker(() => GetJson("/api/results/" + candidateId));
                        var candidateResponse = await OnWorker(() => GetJson("/api/candidates/" + candidateId));
                        DisplayCandidate(candidateResponse);
                        partialSend = remainingOperations.Length == 0;
                        SetStatus("ダミー受信先の受理状況を照会しました。新しい確認では次の未完了操作だけを実行します: "
                            + FormatRemainingOperations() + "\r\n" + PrettyJson(partialResult, 0));
                    }
                    else
                    {
                        lastApprovalSignatureMessage = null;
                        SetStatus("本人確認は確定しませんでした（" + DisplayState(state) + "）。候補は送信されていません。");
                    }
                }
                catch (Exception error) { failure = error; }
                if (failure != null)
                {
                    if (approvalRequest != null)
                    {
                        try
                        {
                            var status = await OnWorker(() => GetJson("/api/approvals/" + approvalRequest));
                            var state = ObjectString(status, "state");
                            if (state == "sent")
                            {
                                var deliveryResult = await OnWorker(() => GetJson("/api/results/" + candidateId));
                                DisplayCandidate(await OnWorker(() => GetJson("/api/candidates/" + candidateId)));
                                partialSend = true;
                                SetStatus("ダミー送信は完了しています。照会結果を表示します。\r\n" + PrettyJson(deliveryResult, 0));
                                return;
                            }
                            if (state == "partial")
                            {
                                var deliveryResult = await OnWorker(() => GetJson("/api/results/" + candidateId));
                                DisplayCandidate(await OnWorker(() => GetJson("/api/candidates/" + candidateId)));
                                partialSend = remainingOperations.Length == 0;
                                SetStatus("ダミー受信先が一部の操作を受理しました。新しい確認では残りだけを実行します: "
                                    + FormatRemainingOperations() + "\r\n" + PrettyJson(deliveryResult, 0));
                                return;
                            }
                        }
                        catch { }
                        try { await OnWorker(() => PostJson("/api/approvals/" + approvalRequest + "/cancel", new { })); }
                        catch { }
                    }
                    lastApprovalSignatureMessage = null;
                    SetStatus("本人確認を完了できませんでした。Windows key とブラウザーの状態を確認してください。");
                }
            }
            finally
            {
                approvalRequest = null;
                busy = false;
                RefreshButtons();
            }
        }

        private async Task RunSignatureBoundaryAsync()
        {
            if (busy || !approvalConfirmed || windowsKeyAuthorization == null
                || registeredPublicBlob == null || lastApprovalSignatureMessage == null)
                return;
            var answer = MessageBox.Show(
                this,
                "直近に本人確認した同じ候補要求を、別の実行ファイルから署名できるか試します。鍵名・公開鍵・署名文だけを渡し、認証値は渡しません。送信先への通信はありません。\n\nWindows の鍵 UI が表示された場合は、一般的な承認だけを選び、PIN や秘密値を求められたら入力せず中止してください。その場合は UI ありの拒否を未確認として記録します。\n\n試験を開始しますか？",
                "別アプリの署名境界試験",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning,
                MessageBoxDefaultButton.Button2);
            if (answer != DialogResult.Yes) return;

            busy = true;
            RefreshButtons();
            try
            {
                var message = lastApprovalSignatureMessage;
                var publicBlob = registeredPublicBlob;
                var silent = await OnWorker(() => RunPeerSignature("silent", publicBlob, message));
                SetStatus("別アプリ（UI なし）: " + silent);
                var interactive = await OnWorker(() => RunPeerSignature("interactive", publicBlob, message));
                var dialog = MessageBox.Show(
                    this,
                    "UI を許可した別アプリの試行中に、Windows の鍵 provider UI が表示されましたか？PIN や秘密値を入力した場合は試験を無効として扱ってください。",
                    "Windows provider UI の観測",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question,
                    MessageBoxDefaultButton.Button2);
                SetStatus(
                    "別アプリ（UI なし）: " + silent
                    + "\r\n別アプリ（UI 許可）: " + interactive
                    + "\r\nWindows provider UI 表示: "
                    + (dialog == DialogResult.Yes ? "あり" : "なし")
                    + "。候補とパスキーの再確認は『候補を確認して本人確認』から行えます。");
            }
            catch (Exception)
            {
                SetStatus("別アプリの署名試験を完了できませんでした。両条件とも未確認として記録してください。");
            }
            finally
            {
                busy = false;
                RefreshButtons();
            }
        }

        private string RunPeerSignature(string mode, byte[] publicBlob, string message)
        {
            var start = new ProcessStartInfo(peerExecutable, mode)
            {
                UseShellExecute = false,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = mode == "silent",
                WindowStyle = mode == "silent" ? ProcessWindowStyle.Hidden : ProcessWindowStyle.Normal,
            };
            using (var process = Process.Start(start))
            {
                process.StandardInput.WriteLine(KeyName);
                process.StandardInput.WriteLine(Convert.ToBase64String(publicBlob));
                process.StandardInput.WriteLine(Convert.ToBase64String(Encoding.ASCII.GetBytes(message)));
                process.StandardInput.Close();
                var output = process.StandardOutput.ReadToEnd().Trim();
                var error = process.StandardError.ReadToEnd().Trim();
                process.WaitForExit();
                if (process.ExitCode != 0) return "試験プログラム失敗 (" + process.ExitCode + "): " + error;
                return output;
            }
        }

        private Tuple<string, Dictionary<string, object>, string> BeginApproval(byte[] authorization)
        {
            using (var key = OpenRegisteredKey(authorization))
            using (var signer = new ECDsaCng(key))
            {
                signer.HashAlgorithm = CngAlgorithm.Sha256;
                var publicBlob = key.Export(CngKeyBlobFormat.EccPublicBlob);
                var publicHash = Hex(SHA256.Create().ComputeHash(publicBlob));
                if (!String.Equals(publicHash, registeredKeyHash, StringComparison.Ordinal))
                    throw new InvalidOperationException("登録済み Windows key がこの Windows 利用者の鍵と一致しません。");

                var start = PostJson("/api/approvals/start", new
                {
                    candidate_id = candidateId,
                    key_name = KeyName,
                    windows_user_hash = userHash,
                    windows_public_key_hash = publicHash,
                });
                var approval = (string)start["request_id"];
                try
                {
                    if (!String.Equals((string)start["candidate_fingerprint"], fingerprint, StringComparison.Ordinal))
                        throw new InvalidOperationException("確認対象の候補が表示内容から変わっています。");
                    var fields = ((string)start["signature_message"]).Split('|');
                    if (fields.Length != 13 || fields[0] != "orca-approval-v1"
                        || fields[1] != approval || fields[2] != candidateId || fields[3] != fingerprint
                        || fields[4] != registeredId || fields[5] != userHash || fields[6] != publicHash
                        || fields[11].Length < 32 || fields[12].Length < 32)
                        throw new InvalidOperationException("署名対象の候補または要求情報を確認できません。");

                    var signature = signer.SignData(Encoding.ASCII.GetBytes((string)start["signature_message"]));
                    var authorizationResult = PostJson("/api/approvals/" + approval + "/proof", new
                    {
                        signature = Convert.ToBase64String(signature),
                    });
                    return Tuple.Create(approval, authorizationResult, (string)start["signature_message"]);
                }
                catch
                {
                    try { PostJson("/api/approvals/" + approval + "/cancel", new { }); }
                    catch { }
                    throw;
                }
            }
        }

        private Dictionary<string, object> FinalizeApproval(byte[] authorization, string requestId)
        {
            var pending = GetJson("/api/approvals/" + requestId);
            var message = ObjectString(pending, "signature_message");
            var fields = message.Split('|');
            if (fields.Length != 13 || fields[0] != "orca-approval-confirm-v1"
                || fields[1] != requestId || fields[2] != candidateId
                || fields[3] != fingerprint || fields[4] != registeredId
                || fields[5] != userHash || fields[6] != registeredKeyHash
                || fields[11].Length < 32 || fields[12].Length < 32
                || Int64.Parse(fields[10]) - Int64.Parse(fields[9]) != 600)
                throw new InvalidOperationException("確定時刻または候補の署名対象を確認できません。");

            using (var key = OpenRegisteredKey(authorization))
            using (var signer = new ECDsaCng(key))
            {
                signer.HashAlgorithm = CngAlgorithm.Sha256;
                var signature = signer.SignData(Encoding.ASCII.GetBytes(message));
                lastApprovalSignatureMessage = message;
                return PostJson("/api/approvals/" + requestId + "/confirm", new
                {
                    signature = Convert.ToBase64String(signature),
                });
            }
        }

        private async Task<string> WaitForApprovalAsync(string requestId)
        {
            var deadline = DateTime.UtcNow.AddSeconds(600);
            while (DateTime.UtcNow < deadline)
            {
                await Task.Delay(1000);
                try
                {
                    var response = await OnWorker(() => GetJson("/api/approvals/" + requestId));
                    var state = ObjectString(response, "state");
                    if (state == "sent" || state == "awaiting_windows_confirmation"
                        || (!sendEnabled && state == "confirmed")
                        || IsTerminal(state)) return state;
                }
                catch (WebException) { }
            }
            try { await OnWorker(() => PostJson("/api/approvals/" + requestId + "/cancel", new { })); }
            catch { }
            return ExpiredState;
        }

        private async Task CancelAsync()
        {
            if (!busy) return;
            try
            {
                if (registrationAttempt != null)
                {
                    await OnWorker(() => PostJson("/api/registration/" + registrationAttempt + "/cancel", new { }));
                    SetStatus("登録を中止しました。未登録の新規 Windows key は処理終了後に削除します。");
                }
                else if (approvalRequest != null)
                {
                    await OnWorker(() => PostJson("/api/approvals/" + approvalRequest + "/cancel", new { }));
                    SetStatus("本人確認を中止しました。候補は送信されません。");
                }
            }
            catch (Exception)
            {
                SetStatus("中止要求を確認できません。WSL2 の状態を照会してください。");
            }
        }

        private async Task CleanupNewKeyAsync()
        {
            if (!createdKeyForRegistration) return;
            try
            {
                var status = await OnWorker(() => GetJson("/api/registration/status"));
                if (ObjectBoolean(status, "registered"))
                {
                    registeredId = ObjectString(status, "registration_id");
                    if (String.Equals(ObjectString(status, "windows_public_key_hash"), registrationKeyHash, StringComparison.Ordinal))
                    {
                        registered = true;
                        registeredKeyHash = registrationKeyHash;
                        windowsKeyReady = windowsKeyAuthorization != null
                            && userHash == ObjectString(status, "windows_user_hash")
                            && registrationKeyHash == registeredKeyHash;
                        trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Registered;
                        createdKeyForRegistration = false;
                        SetStatus("登録済みの Windows key を保持しました。ブラウザー状態を確認してください。");
                        return;
                    }
                    registered = true;
                    trialKeyCleanupOutcome = TrialKeyCleanupOutcome.NotRemoved;
                    windowsKeyReady = false;
                    registeredId = ObjectString(status, "registration_id");
                    registeredKeyHash = ObjectString(status, "windows_public_key_hash");
                    if (windowsKeyAuthorization != null)
                        Array.Clear(windowsKeyAuthorization, 0, windowsKeyAuthorization.Length);
                    windowsKeyAuthorization = null;
                    registeredPublicBlob = null;
                    SetStatus("別の Windows key が登録済みです。今回作成した key は削除しませんでした。");
                    createdKeyForRegistration = false;
                    return;
                }
                await OnWorker(() => { DeleteWindowsKey(registrationKeyHash); return true; });
                trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Removed;
                createdKeyForRegistration = false;
                if (windowsKeyAuthorization != null)
                    Array.Clear(windowsKeyAuthorization, 0, windowsKeyAuthorization.Length);
                windowsKeyAuthorization = null;
                registeredPublicBlob = null;
            }
            catch (Exception)
            {
                trialKeyCleanupOutcome = TrialKeyCleanupOutcome.Unknown;
                SetStatus("登録状態と key 後処理の結果は未確認です。key の保持・削除は断定できません。");
            }
        }

        private void OnFormClosing(object sender, FormClosingEventArgs args)
        {
            if (busy)
            {
                args.Cancel = true;
                MessageBox.Show(
                    this,
                    "処理中です。「中止」を押し、WSL2 の状態確認が終わってから閉じてください。",
                    "処理中",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information);
                return;
            }
            if (windowsKeyAuthorization != null)
                Array.Clear(windowsKeyAuthorization, 0, windowsKeyAuthorization.Length);
            windowsKeyAuthorization = null;
        }

        private static CngKey CreateWindowsKey(byte[] authorization)
        {
            var parameters = new CngKeyCreationParameters
            {
                Provider = PlatformProvider,
                KeyUsage = CngKeyUsages.Signing,
                ExportPolicy = CngExportPolicies.None,
                KeyCreationOptions = CngKeyCreationOptions.None,
            };
            parameters.Parameters.Add(new CngProperty("Length", BitConverter.GetBytes(256), CngPropertyOptions.None));
            parameters.Parameters.Add(new CngProperty("PCP_USAGEAUTH", authorization, CngPropertyOptions.None));
            var key = CngKey.Create(CngAlgorithm.ECDsaP256, KeyName, parameters);
            try
            {
                key.SetProperty(new CngProperty("PCP_USAGEAUTH", authorization, CngPropertyOptions.None));
                return key;
            }
            catch
            {
                try { key.Delete(); }
                finally { key.Dispose(); }
                throw;
            }
        }

        private static CngKey OpenRegisteredKey(byte[] authorization)
        {
            if (authorization == null || authorization.Length != 20)
                throw new InvalidOperationException("このプロセスは専用試験 key の認証値を保持していません。");
            if (!CngKey.Exists(KeyName, PlatformProvider))
                throw new InvalidOperationException("Windows key がありません。登録し直してください。");
            var key = CngKey.Open(KeyName, PlatformProvider);
            try
            {
                key.SetProperty(new CngProperty("PCP_USAGEAUTH", authorization, CngPropertyOptions.None));
                return key;
            }
            catch
            {
                key.Dispose();
                throw;
            }
        }

        private static bool LocalWindowsKeyMatches(string expectedHash)
        {
            try
            {
                using (var key = CngKey.Open(KeyName, PlatformProvider))
                using (var digest = SHA256.Create())
                    return String.Equals(
                        Hex(digest.ComputeHash(key.Export(CngKeyBlobFormat.EccPublicBlob))),
                        expectedHash,
                        StringComparison.Ordinal);
            }
            catch (CryptographicException) { return false; }
        }

        private void DeleteWindowsKey(string expectedHash)
        {
            if (String.IsNullOrEmpty(expectedHash))
                throw new InvalidOperationException("Windows key の登録 fingerprint がありません。");
            if (fixedDemoTest)
                TestFingerprintRecord.VerifyCurrent(testSessionName, expectedHash);
            if (!CngKey.Exists(KeyName, PlatformProvider))
            {
                if (fixedDemoTest)
                    TestFingerprintRecord.DeleteCurrent(testSessionName, expectedHash);
                return;
            }
            using (var key = CngKey.Open(
                KeyName, PlatformProvider, CngKeyOpenOptions.Silent))
            using (var digest = SHA256.Create())
            {
                var publicBlob = key.Export(CngKeyBlobFormat.EccPublicBlob);
                if (fixedDemoTest) ValidateTrialKey(key, publicBlob);
                var actualHash = Hex(digest.ComputeHash(publicBlob));
                if (!String.Equals(actualHash, expectedHash, StringComparison.Ordinal))
                    throw new InvalidOperationException("Windows key の fingerprint が一致しないため削除しません。");
                key.Delete();
            }
            if (CngKey.Exists(KeyName, PlatformProvider))
                throw new InvalidOperationException("Windows key の削除を確認できません。");
            if (fixedDemoTest)
                TestFingerprintRecord.DeleteCurrent(testSessionName, expectedHash);
        }

        private static void DeleteCreatedWindowsKey(CngKey key, string expectedHash)
        {
            if (String.IsNullOrEmpty(expectedHash)
                || key.KeyName != KeyName
                || key.Provider.Provider != PlatformProvider.Provider)
                throw new InvalidOperationException("作成した専用 Windows key を確認できません。");
            using (var digest = SHA256.Create())
            {
                var actualHash = Hex(digest.ComputeHash(key.Export(CngKeyBlobFormat.EccPublicBlob)));
                if (!String.Equals(actualHash, expectedHash, StringComparison.Ordinal))
                    throw new InvalidOperationException("作成した Windows key の fingerprint が一致しません。");
            }
            key.Delete();
            if (CngKey.Exists(KeyName, PlatformProvider))
                throw new InvalidOperationException("作成した Windows key の削除を確認できません。");
        }

        private static void ValidateTrialKey(CngKey key, byte[] publicBlob)
        {
            var curveName = Encoding.Unicode.GetString(
                key.GetProperty("ECCCurveName", CngPropertyOptions.None).GetValue());
            ValidateTrialKeyAttributes(
                key.KeyName,
                key.Provider.Provider,
                key.AlgorithmGroup.AlgorithmGroup,
                publicBlob,
                curveName,
                key.KeyUsage,
                key.ExportPolicy,
                key.IsEphemeral,
                key.IsMachineKey);
        }

        internal static void ValidateTrialKeyAttributes(
            string keyName, string providerName, string algorithmGroup, byte[] publicBlob,
            string curveName, CngKeyUsages keyUsage, CngExportPolicies exportPolicy,
            bool isEphemeral, bool isMachineKey)
        {
            var failures = FindTrialKeyAttributeFailures(
                keyName, providerName, algorithmGroup, publicBlob, curveName,
                keyUsage, exportPolicy, isEphemeral, isMachineKey);
            if (failures != TrialKeyAttributeFailures.None)
                throw new TrialKeyValidationException(failures);
        }

        private static TrialKeyAttributeFailures FindTrialKeyAttributeFailures(
            string keyName, string providerName, string algorithmGroup, byte[] publicBlob,
            string curveName, CngKeyUsages keyUsage, CngExportPolicies exportPolicy,
            bool isEphemeral, bool isMachineKey)
        {
            var failures = TrialKeyAttributeFailures.None;
            if (keyName != KeyName) failures |= TrialKeyAttributeFailures.KeyName;
            if (providerName != PlatformProvider.Provider) failures |= TrialKeyAttributeFailures.Provider;
            if (algorithmGroup != CngAlgorithmGroup.ECDsa.AlgorithmGroup)
                failures |= TrialKeyAttributeFailures.AlgorithmGroup;
            if (!IsTrialP256EcdsaPublicBlob(publicBlob))
                failures |= TrialKeyAttributeFailures.PublicBlob;
            var normalizedCurveName = curveName.TrimEnd('\0');
            if (normalizedCurveName != "nistP256" && normalizedCurveName != "secP256r1")
                failures |= TrialKeyAttributeFailures.CurveName;
            if (keyUsage != CngKeyUsages.Signing) failures |= TrialKeyAttributeFailures.KeyUsage;
            if (exportPolicy != CngExportPolicies.None) failures |= TrialKeyAttributeFailures.ExportPolicy;
            if (isEphemeral) failures |= TrialKeyAttributeFailures.Ephemeral;
            if (isMachineKey) failures |= TrialKeyAttributeFailures.MachineKey;
            return failures;
        }

        internal static bool IsTrialP256EcdsaPublicBlob(byte[] publicBlob)
        {
            return publicBlob != null
                && publicBlob.Length == 72
                && publicBlob[0] == (byte)'E'
                && publicBlob[1] == (byte)'C'
                && publicBlob[2] == (byte)'S'
                && publicBlob[3] == (byte)'1'
                && publicBlob[4] == 32
                && publicBlob[5] == 0
                && publicBlob[6] == 0
                && publicBlob[7] == 0;
        }

        private static string CurrentWindowsUserHash()
        {
            using (var identity = WindowsIdentity.GetCurrent())
            using (var digest = SHA256.Create())
                return Hex(digest.ComputeHash(Encoding.UTF8.GetBytes(KeyUserHashPrefix + identity.User.Value)));
        }

        private static string Hex(byte[] value)
        {
            var builder = new StringBuilder(value.Length * 2);
            foreach (var item in value) builder.Append(item.ToString("x2"));
            return builder.ToString();
        }

        private static bool ObjectBoolean(Dictionary<string, object> value, string key)
        {
            return value.ContainsKey(key) && value[key] is bool && (bool)value[key];
        }

        private static string ObjectString(Dictionary<string, object> value, string key)
        {
            if (!value.ContainsKey(key) || !(value[key] is string))
                throw new InvalidOperationException("応答項目を確認できません: " + key);
            return (string)value[key];
        }

        private static bool IsTerminal(string state)
        {
            return state == "cancelled" || state == "rejected" || state == "failed"
                || state == "partial" || state == "expired" || state == "registered";
        }

        private static string DisplayState(string state)
        {
            if (state == "cancelled") return "中止";
            if (state == "rejected") return "拒否";
            if (state == ExpiredState) return "期限切れ";
            if (state == "registered") return "登録済み";
            if (state == "failed") return "失敗";
            if (state == "partial") return "一部送信済み。再送せず状態を照会してください";
            if (state == "sent") return "ダミー送信済み";
            return "確認中";
        }

        internal static string FormatRegistrationFailure(
            RegistrationFailureStage stage, Exception error,
            TrialKeyCleanupOutcome cleanup)
        {
            string category = RegistrationFailureCategory(error);
            return "登録に失敗しました（" + RegistrationFailureStageName(stage) + " / "
                + category + "）。" + TrialKeyCleanupMessage(cleanup)
                + "同じ試験鍵を自動で再作成しません。";
        }

        private static string RegistrationFailureStageName(RegistrationFailureStage stage)
        {
            switch (stage)
            {
                case RegistrationFailureStage.KeyCreation: return "鍵作成";
                case RegistrationFailureStage.KeyValidation: return "属性チェック";
                case RegistrationFailureStage.FingerprintSave: return "指紋保存";
                case RegistrationFailureStage.RegistrationRequest: return "要求送信";
                case RegistrationFailureStage.SignatureCreation: return "署名";
                case RegistrationFailureStage.ProofSubmission: return "証明送信";
                case RegistrationFailureStage.BrowserLaunch: return "ブラウザー起動";
                case RegistrationFailureStage.RegistrationWait: return "登録状態照会";
                default: return "登録処理";
            }
        }

        private static string TrialKeyCleanupMessage(TrialKeyCleanupOutcome cleanup)
        {
            switch (cleanup)
            {
                case TrialKeyCleanupOutcome.NotStarted: return "試験鍵の後処理は未開始です。";
                case TrialKeyCleanupOutcome.NotCreated: return "専用試験鍵がないことを確認しました。";
                case TrialKeyCleanupOutcome.KeyRemoved: return "今回作成した試験鍵の削除を確認しました。指紋記録の状態は未確認です。";
                case TrialKeyCleanupOutcome.Removed: return "今回の試験鍵と指紋記録の削除を確認しました。";
                case TrialKeyCleanupOutcome.Registered: return "登録済みを確認したため試験鍵を保持しています。";
                case TrialKeyCleanupOutcome.NotRemoved: return "試験鍵の削除は行っていません。";
                default: return "試験鍵と指紋記録の状態は未確認です。";
            }
        }

        private static string RegistrationFailureCategory(Exception error)
        {
            var trialKeyError = error as TrialKeyValidationException;
            if (trialKeyError != null)
                return TrialKeyValidationCategory(trialKeyError.Failures);
            var webError = error as WebException;
            if (webError != null)
            {
                if (webError.Status == WebExceptionStatus.Timeout) return "通信タイムアウト";
                if (webError.Status == WebExceptionStatus.ConnectFailure
                    || webError.Status == WebExceptionStatus.NameResolutionFailure)
                    return "接続失敗";
                if (webError.Status == WebExceptionStatus.ProtocolError)
                {
                    var response = webError.Response as HttpWebResponse;
                    if (response != null)
                    {
                        if (response.StatusCode == HttpStatusCode.BadRequest) return "HTTP 400";
                        if (response.StatusCode == HttpStatusCode.Forbidden) return "HTTP 403";
                        if (response.StatusCode == HttpStatusCode.Conflict) return "HTTP 409";
                    }
                    return "HTTP 応答拒否";
                }
                return "通信失敗";
            }
            var cryptoError = error as CryptographicException;
            if (cryptoError != null)
                return "CNG 暗号処理エラー" + SafeCryptographicHresult(cryptoError.HResult);
            if (error is UnauthorizedAccessException) return "アクセス拒否";
            if (error is IOException) return "保存先エラー";
            if (error is FormatException) return "応答形式エラー";
            if (error is InvalidOperationException) return "検査拒否";
            if (error is ArgumentException) return "要求形式エラー";
            if (error is System.ComponentModel.Win32Exception) return "Windows 操作エラー";
            return "予期しない失敗";
        }

        private static string TrialKeyValidationCategory(TrialKeyAttributeFailures failures)
        {
            var labels = new List<string>();
            if ((failures & TrialKeyAttributeFailures.KeyName) != 0) labels.Add("鍵名");
            if ((failures & TrialKeyAttributeFailures.Provider) != 0) labels.Add("プロバイダー");
            if ((failures & TrialKeyAttributeFailures.AlgorithmGroup) != 0) labels.Add("アルゴリズム群");
            if ((failures & TrialKeyAttributeFailures.PublicBlob) != 0) labels.Add("公開鍵形式・サイズ");
            if ((failures & TrialKeyAttributeFailures.CurveName) != 0) labels.Add("曲線");
            if ((failures & TrialKeyAttributeFailures.KeyUsage) != 0) labels.Add("用途");
            if ((failures & TrialKeyAttributeFailures.ExportPolicy) != 0) labels.Add("秘密鍵エクスポート設定");
            if ((failures & TrialKeyAttributeFailures.Ephemeral) != 0) labels.Add("永続性");
            if ((failures & TrialKeyAttributeFailures.MachineKey) != 0) labels.Add("利用者スコープ");
            return labels.Count == 0
                ? "検査拒否"
                : "検査拒否（" + String.Join("、", labels.ToArray()) + "）";
        }

        private static string SafeCryptographicHresult(int hresult)
        {
            switch (hresult)
            {
                case unchecked((int)0x8009000B):
                case unchecked((int)0x80090010):
                case unchecked((int)0x80090016):
                case unchecked((int)0x80090029):
                case unchecked((int)0x80090030):
                case unchecked((int)0x80090035):
                case unchecked((int)0x80290407):
                    return " (0x" + hresult.ToString("X8") + ")";
                default:
                    return "";
            }
        }

        private void OpenBrowser(string address)
        {
            Process.Start(new ProcessStartInfo(address) { UseShellExecute = true });
        }

        private void RefreshButtons()
        {
            if (fixedDemoTest)
            {
                registerButton.Text = testKeyCreationAttempted
                    ? "固定 demo の試験登録は開始済みです"
                    : preflightAccessSeen
                        ? "接続確認後に試験登録を開始"
                        : "ブラウザー接続を確認";
                registerButton.Enabled = !busy && fingerprint != null
                    && !testKeyCreationAttempted && !registered && !canReuseRegisteredKey;
            }
            else
            {
                registerButton.Text = registered
                    ? "パスキー登録を更新"
                    : (canReuseRegisteredKey ? "既存 key で登録を再試行" : "この Windows 利用者を登録");
                registerButton.Enabled = !busy && fingerprint != null
                    && (!registered || windowsKeyReady)
                    && (!canReuseRegisteredKey || windowsKeyAuthorization != null);
            }
            approveButton.Enabled = !busy && registered && windowsKeyReady
                && fingerprint != null && !partialSend;
            signatureBoundaryButton.Enabled = !busy && approvalConfirmed && windowsKeyReady
                && windowsKeyAuthorization != null && registeredPublicBlob != null
                && lastApprovalSignatureMessage != null;
            cancelButton.Enabled = busy && (registrationAttempt != null || approvalRequest != null);
        }

        private string FormatRemainingOperations()
        {
            var names = new List<string>();
            foreach (var operation in remainingOperations)
            {
                if (Object.Equals(operation, "push")) names.Add("push");
                else if (Object.Equals(operation, "pull_request")) names.Add("PR 操作");
            }
            return names.Count == 0 ? "ありません" : String.Join("、", names.ToArray());
        }

        private void SetStatus(string text)
        {
            if (InvokeRequired)
            {
                BeginInvoke(new Action<string>(SetStatus), text);
                return;
            }
            stateLabel.Text = text;
        }

        private string PrettyJson(object value, int depth)
        {
            var dictionary = value as Dictionary<string, object>;
            if (dictionary != null)
            {
                if (dictionary.Count == 0) return "{}";
                var lines = new List<string>();
                foreach (var item in dictionary)
                    lines.Add(Indent(depth + 1) + json.Serialize(item.Key) + ": " + PrettyJson(item.Value, depth + 1));
                return "{\r\n" + String.Join(",\r\n", lines) + "\r\n" + Indent(depth) + "}";
            }
            var list = value as object[];
            if (list != null)
            {
                if (list.Length == 0) return "[]";
                var lines = new List<string>();
                foreach (var item in list) lines.Add(Indent(depth + 1) + PrettyJson(item, depth + 1));
                return "[\r\n" + String.Join(",\r\n", lines) + "\r\n" + Indent(depth) + "]";
            }
            return json.Serialize(value);
        }

        private static string Indent(int depth)
        {
            return new String(' ', depth * 2);
        }
    }

    public static class Program
    {
        private static string UserObjectSuffix()
        {
            using (var identity = WindowsIdentity.GetCurrent())
            {
                if (identity.User == null) throw new InvalidOperationException("Windows 利用者を確認できません。");
                return identity.User.Value;
            }
        }

        private static string MutexName()
        {
            return "Local\\OrcaPublication714-" + UserObjectSuffix();
        }

        private static string PipeName()
        {
            return "OrcaPublication714-" + UserObjectSuffix();
        }

        private static PipeSecurity CurrentUserPipeSecurity()
        {
            var security = new PipeSecurity();
            security.SetAccessRuleProtection(true, false);
            using (var identity = WindowsIdentity.GetCurrent())
            {
                if (identity.User == null) throw new InvalidOperationException("Windows 利用者を確認できません。");
                security.AddAccessRule(new PipeAccessRule(
                    identity.User, PipeAccessRights.ReadWrite, AccessControlType.Allow));
            }
            return security;
        }

        internal static void StartHandoffListener(PublicationForm form)
        {
            var listener = new Thread(() =>
            {
                while (!form.IsDisposed)
                {
                    try
                    {
                        using (var pipe = new NamedPipeServerStream(
                            PipeName(), PipeDirection.InOut, 1, PipeTransmissionMode.Byte,
                            PipeOptions.None, 128, 128, CurrentUserPipeSecurity()))
                        {
                            pipe.WaitForConnection();
                            pipe.ReadTimeout = 5000;
                            int length = pipe.ReadByte();
                            byte[] bytes = length == 9 || length == 64 ? new byte[length] : new byte[0];
                            int offset = 0;
                            while (offset < bytes.Length)
                            {
                                int count = pipe.Read(bytes, offset, bytes.Length - offset);
                                if (count == 0) break;
                                offset += count;
                            }
                            var candidateId = Encoding.ASCII.GetString(bytes);
                            bool accepted = bytes.Length == length && offset == bytes.Length
                                && System.Text.RegularExpressions.Regex.IsMatch(
                                    candidateId, "\\A(?:[0-9a-f]{64}|demo-0096)\\z")
                                && DispatchCandidate(form, candidateId);
                            pipe.WriteByte(accepted ? (byte)1 : (byte)0);
                            pipe.Flush();
                        }
                    }
                    catch (IOException) { }
                    catch (TimeoutException) { }
                    catch (ObjectDisposedException) { return; }
                    catch (InvalidOperationException) { return; }
                }
            });
            listener.IsBackground = true;
            listener.Start();
        }

        private static bool DispatchCandidate(PublicationForm form, string candidateId)
        {
            using (var completed = new ManualResetEvent(false))
            {
                bool accepted = false;
                try
                {
                    form.BeginInvoke(new MethodInvoker(async delegate
                    {
                        try { accepted = await form.SwitchCandidateAsync(candidateId); }
                        catch (Exception) { accepted = false; }
                        finally { completed.Set(); }
                    }));
                    completed.WaitOne();
                    return accepted;
                }
                catch (InvalidOperationException) { return false; }
            }
        }

        private static bool ForwardCandidateToPrimary(string candidateId)
        {
            var payload = Encoding.ASCII.GetBytes(candidateId);
            for (int attempt = 0; attempt < 120; attempt++)
            {
                try
                {
                    using (var pipe = new NamedPipeClientStream(
                        ".", PipeName(), PipeDirection.InOut, PipeOptions.None))
                    {
                        pipe.Connect(500);
                        pipe.ReadTimeout = 120000;
                        pipe.WriteTimeout = 5000;
                        pipe.WriteByte((byte)payload.Length);
                        pipe.Write(payload, 0, payload.Length);
                        pipe.Flush();
                        return pipe.ReadByte() == 1;
                    }
                }
                catch (IOException) { Thread.Sleep(100); }
                catch (TimeoutException) { Thread.Sleep(100); }
            }
            return false;
        }

        private static void WaitForPrimaryExit(Mutex mutex)
        {
            try { mutex.WaitOne(); }
            catch (AbandonedMutexException) { }
            mutex.ReleaseMutex();
        }

        [STAThread]
        private static void Main(string[] arguments)
        {
            Uri origin;
            bool fixedDemoTest = arguments.Length == 5
                && arguments[3] == "--fixed-demo-test"
                && arguments[1] == "demo-0096"
                && System.Text.RegularExpressions.Regex.IsMatch(
                    arguments[4], "\\Aorca-publication-test\\.[A-Za-z0-9]{6}\\z");
            bool peerIsExpected = false;
            if (arguments.Length == 3 || fixedDemoTest)
            {
                try
                {
                    peerIsExpected = String.Equals(
                        System.IO.Path.GetFullPath(arguments[2]),
                        System.IO.Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "OrcaPublicationPeer.exe"),
                        StringComparison.OrdinalIgnoreCase);
                }
                catch (ArgumentException) { }
            }
            if ((arguments.Length != 3 && !fixedDemoTest)
                || !Uri.TryCreate(arguments[0], UriKind.Absolute, out origin)
                || origin.Scheme != Uri.UriSchemeHttp || origin.Host != "localhost"
                || !String.IsNullOrEmpty(origin.UserInfo)
                || origin.AbsolutePath != "/"
                || !String.IsNullOrEmpty(origin.Query)
                || !String.IsNullOrEmpty(origin.Fragment)
                || !System.Text.RegularExpressions.Regex.IsMatch(
                    arguments[1], "\\A(?:[0-9a-f]{64}|demo-0096)\\z")
                || !peerIsExpected)
            {
                MessageBox.Show("WSL2 の確認サービスを確認できません。", "Orca", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            bool createdNew;
            using (var instance = new Mutex(true, MutexName(), out createdNew))
            {
                if (!createdNew)
                {
                    if (!ForwardCandidateToPrimary(arguments[1]))
                    {
                        MessageBox.Show("元の WSL2 確認サービスで候補を確認できません。候補は切り替えていません。", "Orca", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        return;
                    }
                    WaitForPrimaryExit(instance);
                    return;
                }
                try
                {
                    Application.EnableVisualStyles();
                    Application.SetCompatibleTextRenderingDefault(false);
                    Application.Run(new PublicationForm(
                        origin.GetLeftPart(UriPartial.Authority), arguments[1], arguments[2],
                        fixedDemoTest, fixedDemoTest ? arguments[4] : null));
                }
                finally { instance.ReleaseMutex(); }
            }
        }
    }
}
