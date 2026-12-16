using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Net;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;

namespace OrcaPublication
{
    public sealed class PublicationForm : Form
    {
        private const string KeyName = "OrcaPublicationDemo0096";
        private const string CandidateId = "demo-0096";
        private const string KeyUserHashPrefix = "orca-publication-user-v1|";
        private static readonly CngProvider PlatformProvider = new CngProvider("Microsoft Platform Crypto Provider");

        private readonly string origin;
        private readonly JavaScriptSerializer json;
        private readonly Label stateLabel;
        private readonly TextBox candidateBox;
        private readonly Button registerButton;
        private readonly Button approveButton;
        private readonly Button cancelButton;

        private string fingerprint;
        private string userHash;
        private string registeredKeyHash;
        private string registrationKeyHash;
        private string registrationAttempt;
        private string approvalRequest;
        private bool registered;
        private bool windowsKeyReady;
        private bool busy;
        private bool createdKeyForRegistration;

        public PublicationForm(string serviceOrigin, string candidateId)
        {
            origin = serviceOrigin.TrimEnd('/');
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
                Text = "送信されない固定の公開候補です。全項目を確認してから操作してください。",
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
            registerButton = new Button { AutoSize = true, Enabled = false, Text = "この Windows 利用者を登録" };
            approveButton = new Button { AutoSize = true, Enabled = false, Text = "候補を確認して本人確認" };
            cancelButton = new Button { AutoSize = true, Text = "中止", Enabled = false };
            buttons.Controls.Add(registerButton);
            buttons.Controls.Add(approveButton);
            buttons.Controls.Add(cancelButton);
            layout.Controls.Add(buttons, 0, 3);
            Controls.Add(layout);

            registerButton.Click += async delegate { await RegisterAsync(); };
            approveButton.Click += async delegate { await ApproveAsync(); };
            cancelButton.Click += async delegate { await CancelAsync(); };
            FormClosing += OnFormClosing;
            Shown += async delegate { await LoadCandidateAsync(candidateId); };
        }

        private string Api(string path)
        {
            return origin + path;
        }

        private Dictionary<string, object> GetJson(string path)
        {
            var request = (HttpWebRequest)WebRequest.Create(Api(path));
            request.Method = "GET";
            request.Proxy = null;
            request.Timeout = 5000;
            request.ReadWriteTimeout = 5000;
            using (var response = (HttpWebResponse)request.GetResponse())
            using (var reader = new System.IO.StreamReader(response.GetResponseStream(), Encoding.UTF8))
            {
                var value = json.Deserialize<Dictionary<string, object>>(reader.ReadToEnd());
                if (value == null) throw new InvalidOperationException("応答形式を確認できません。");
                return value;
            }
        }

        private Dictionary<string, object> PostJson(string path, object body)
        {
            var bytes = Encoding.UTF8.GetBytes(json.Serialize(body));
            var request = (HttpWebRequest)WebRequest.Create(Api(path));
            request.Method = "POST";
            request.Proxy = null;
            request.Timeout = 10000;
            request.ReadWriteTimeout = 10000;
            request.ContentType = "application/json; charset=utf-8";
            request.Headers["Origin"] = origin;
            request.ContentLength = bytes.Length;
            using (var stream = request.GetRequestStream()) stream.Write(bytes, 0, bytes.Length);
            using (var response = (HttpWebResponse)request.GetResponse())
            using (var reader = new System.IO.StreamReader(response.GetResponseStream(), Encoding.UTF8))
            {
                var value = json.Deserialize<Dictionary<string, object>>(reader.ReadToEnd());
                if (value == null) throw new InvalidOperationException("応答形式を確認できません。");
                return value;
            }
        }

        private async Task<T> OnWorker<T>(Func<T> operation)
        {
            return await Task.Run(operation);
        }

        private async Task LoadCandidateAsync(string candidateId)
        {
            if (candidateId != CandidateId)
            {
                SetStatus("指定された候補を表示できません。アプリを終了してください。");
                return;
            }
            try
            {
                var response = await OnWorker(() => GetJson("/api/candidates/" + CandidateId));
                var canonical = (string)response["canonical_candidate"];
                fingerprint = (string)response["fingerprint"];
                var computed = Hex(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(canonical)));
                if (!String.Equals(computed, fingerprint, StringComparison.Ordinal))
                    throw new InvalidOperationException("候補の指紋が一致しません。");

                var candidate = json.DeserializeObject(canonical);
                candidateBox.Text = PrettyJson(candidate, 0);
                userHash = CurrentWindowsUserHash();
                var status = await OnWorker(() => GetJson("/api/registration/status"));
                registered = ObjectBoolean(status, "registered");
                if (registered)
                {
                    registeredKeyHash = ObjectString(status, "windows_public_key_hash");
                    windowsKeyReady = userHash == ObjectString(status, "windows_user_hash")
                        && await OnWorker(() => LocalWindowsKeyMatches(registeredKeyHash));
                    if (windowsKeyReady)
                        SetStatus("この Windows 利用者の登録があります。候補を確認後、必要なときだけ本人確認を開始できます。");
                    else
                        SetStatus("このサービスには登録がありますが、この Windows 利用者の key と一致しません。本人確認を開始できません。");
                }
                else
                {
                    windowsKeyReady = false;
                    SetStatus("未登録です。登録ボタンを押すまで Windows key もパスキーも作成・起動しません。");
                }
                RefreshButtons();
            }
            catch (Exception)
            {
                SetStatus("候補または登録状態を確認できません。WSL2 の確認サービスと Windows key を確認してください。");
            }
        }

        private async Task RegisterAsync()
        {
            if (busy || registered || fingerprint == null) return;
            var answer = MessageBox.Show(
                this,
                "この Windows 利用者用の CNG 署名鍵を登録します。続いてブラウザーでパスキー登録を開始できます。\n\n登録操作を続けますか？",
                "Windows 利用者の登録",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Question,
                MessageBoxDefaultButton.Button2);
            if (answer != DialogResult.Yes) return;

            busy = true;
            registrationAttempt = null;
            createdKeyForRegistration = false;
            RefreshButtons();
            SetStatus("登録要求を準備しています。ブラウザーの登録操作は別途ボタンを押すまで始まりません。");
            Exception failure = null;
            try
            {
                try
                {
                    var setup = await OnWorker(() => BeginRegistration());
                    registrationAttempt = setup.Item1;
                    createdKeyForRegistration = setup.Item2;
                    registrationKeyHash = setup.Item4;
                    OpenBrowser(new Uri(Api((string)setup.Item3["registration_url"])).AbsoluteUri);
                    SetStatus("ブラウザーで「パスキー登録を開始」を押してください。スマートフォンを優先して選べます。");
                    var state = await WaitForRegistrationAsync(registrationAttempt);
                    if (state == "registered")
                    {
                        registered = true;
                        createdKeyForRegistration = false;
                        var status = await OnWorker(() => GetJson("/api/registration/status"));
                        registeredKeyHash = ObjectString(status, "windows_public_key_hash");
                    windowsKeyReady = userHash == ObjectString(status, "windows_user_hash")
                        && registrationKeyHash == registeredKeyHash;
                        SetStatus("登録が完了しました。候補の送信は行っていません。");
                    }
                    else
                    {
                        await CleanupNewKeyAsync();
                        if (!registered)
                            SetStatus("登録は完了していません（" + DisplayState(state) + "）。確認できた場合は新規の未登録 Windows key を削除しました。");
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
                    if (registered)
                        SetStatus("登録済みの Windows key を保持しました。WSL2 の状態を確認してください。");
                    else
                        SetStatus("登録を完了できませんでした。WSL2 の確認サービスと Windows key を確認してください。");
                }
            }
            finally
            {
                registrationAttempt = null;
                busy = false;
                RefreshButtons();
            }
        }

        private Tuple<string, bool, Dictionary<string, object>, string> BeginRegistration()
        {
            CngKey key;
            bool created = false;
            if (CngKey.Exists(KeyName, PlatformProvider))
            {
                key = CngKey.Open(KeyName, PlatformProvider);
            }
            else
            {
                key = CreateWindowsKey();
                created = true;
            }
            string attempt = null;
            try
            {
                using (key)
                using (var signer = new ECDsaCng(key))
                {
                    signer.HashAlgorithm = CngAlgorithm.Sha256;
                    var publicBlob = key.Export(CngKeyBlobFormat.EccPublicBlob);
                    var keyHash = Hex(SHA256.Create().ComputeHash(publicBlob));
                    var start = PostJson("/api/registration/start", new
                    {
                        key_name = KeyName,
                        windows_user_hash = userHash,
                        windows_public_key = Convert.ToBase64String(publicBlob),
                    });
                    attempt = (string)start["attempt_id"];
                    var signature = signer.SignData(Encoding.ASCII.GetBytes((string)start["signature_message"]));
                    var result = PostJson("/api/registration/" + attempt + "/proof", new
                    {
                        signature = Convert.ToBase64String(signature),
                    });
                    return Tuple.Create(attempt, created, result, keyHash);
                }
            }
            catch
            {
                if (attempt != null)
                {
                    try { PostJson("/api/registration/" + attempt + "/cancel", new { }); }
                    catch { }
                }
                if (created) DeleteWindowsKey();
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
            return "期限切れ";
        }

        private async Task ApproveAsync()
        {
            if (busy || !registered || !windowsKeyReady || fingerprint == null) return;
            var answer = MessageBox.Show(
                this,
                "表示中の全候補項目を確認してください。続行すると、その候補全体の指紋とチャレンジを Windows key で署名し、続いてパスキーで本人確認します。\n\n外部への送信は行いません。続けますか？",
                "固定候補の確認",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning,
                MessageBoxDefaultButton.Button2);
            if (answer != DialogResult.Yes) return;

            busy = true;
            approvalRequest = null;
            RefreshButtons();
            SetStatus("確認した固定候補の本人確認を準備しています。");
            Exception failure = null;
            try
            {
                try
                {
                    var result = await OnWorker(() => BeginApproval());
                    approvalRequest = result.Item1;
                    OpenBrowser(new Uri(Api((string)result.Item2["authorization_url"])).AbsoluteUri);
                    SetStatus("ブラウザーで「本人確認を開始」を押してください。認証器はその操作後に起動します。");
                    var state = await WaitForApprovalAsync(approvalRequest);
                    if (state == "confirmed")
                        SetStatus("本人確認が完了しました。候補の送信は行っていません。");
                    else
                        SetStatus("本人確認は確定しませんでした（" + DisplayState(state) + "）。候補は送信されていません。");
                }
                catch (Exception error) { failure = error; }
                if (failure != null)
                {
                    if (approvalRequest != null)
                    {
                        try { await OnWorker(() => PostJson("/api/approvals/" + approvalRequest + "/cancel", new { })); }
                        catch { }
                    }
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

        private Tuple<string, Dictionary<string, object>> BeginApproval()
        {
            using (var key = OpenRegisteredKey())
            using (var signer = new ECDsaCng(key))
            {
                signer.HashAlgorithm = CngAlgorithm.Sha256;
                var publicBlob = key.Export(CngKeyBlobFormat.EccPublicBlob);
                var publicHash = Hex(SHA256.Create().ComputeHash(publicBlob));
                if (!String.Equals(publicHash, registeredKeyHash, StringComparison.Ordinal))
                    throw new InvalidOperationException("登録済み Windows key がこの Windows 利用者の鍵と一致しません。");

                var start = PostJson("/api/approvals/start", new
                {
                    candidate_id = CandidateId,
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
                        || fields[1] != approval || fields[2] != CandidateId || fields[3] != fingerprint)
                        throw new InvalidOperationException("署名対象の候補または要求情報を確認できません。");

                    var signature = signer.SignData(Encoding.ASCII.GetBytes((string)start["signature_message"]));
                    var authorization = PostJson("/api/approvals/" + approval + "/proof", new
                    {
                        signature = Convert.ToBase64String(signature),
                    });
                    return Tuple.Create(approval, authorization);
                }
                catch
                {
                    try { PostJson("/api/approvals/" + approval + "/cancel", new { }); }
                    catch { }
                    throw;
                }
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
                    if (state == "confirmed" || IsTerminal(state)) return state;
                }
                catch (WebException) { }
            }
            try { await OnWorker(() => PostJson("/api/approvals/" + requestId + "/cancel", new { })); }
            catch { }
            return "期限切れ";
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
                    if (String.Equals(ObjectString(status, "windows_public_key_hash"), registrationKeyHash, StringComparison.Ordinal))
                    {
                        registered = true;
                        registeredKeyHash = registrationKeyHash;
                        windowsKeyReady = userHash == ObjectString(status, "windows_user_hash")
                            && registrationKeyHash == registeredKeyHash;
                        createdKeyForRegistration = false;
                        SetStatus("登録済みの Windows key を保持しました。ブラウザー状態を確認してください。");
                        return;
                    }
                    registered = true;
                    windowsKeyReady = false;
                    registeredKeyHash = ObjectString(status, "windows_public_key_hash");
                    SetStatus("別の Windows key が登録済みです。今回作成した key は削除しませんでした。");
                    createdKeyForRegistration = false;
                    return;
                }
                await OnWorker(() => { DeleteWindowsKey(); return true; });
                createdKeyForRegistration = false;
            }
            catch (Exception)
            {
                SetStatus("登録状態を確認できないため、Windows key を保持しました。");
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
            }
        }

        private static CngKey CreateWindowsKey()
        {
            // shortcut: another process under this Windows user may use the non-exportable key; #717 must restrict key use before any real send path.
            var parameters = new CngKeyCreationParameters
            {
                Provider = PlatformProvider,
                KeyUsage = CngKeyUsages.Signing,
                ExportPolicy = CngExportPolicies.None,
                KeyCreationOptions = CngKeyCreationOptions.None,
            };
            parameters.Parameters.Add(new CngProperty("Length", BitConverter.GetBytes(256), CngPropertyOptions.None));
            return CngKey.Create(CngAlgorithm.ECDsaP256, KeyName, parameters);
        }

        private static CngKey OpenRegisteredKey()
        {
            if (!CngKey.Exists(KeyName, PlatformProvider))
                throw new InvalidOperationException("Windows key がありません。登録し直してください。");
            return CngKey.Open(KeyName, PlatformProvider);
        }

        private static bool LocalWindowsKeyMatches(string expectedHash)
        {
            try
            {
                using (var key = OpenRegisteredKey())
                using (var digest = SHA256.Create())
                    return String.Equals(
                        Hex(digest.ComputeHash(key.Export(CngKeyBlobFormat.EccPublicBlob))),
                        expectedHash,
                        StringComparison.Ordinal);
            }
            catch (CryptographicException) { return false; }
        }

        private static void DeleteWindowsKey()
        {
            if (!CngKey.Exists(KeyName, PlatformProvider)) return;
            using (var key = CngKey.Open(KeyName, PlatformProvider)) key.Delete();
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
            return state == "cancelled" || state == "rejected" || state == "expired" || state == "registered";
        }

        private static string DisplayState(string state)
        {
            if (state == "cancelled") return "中止";
            if (state == "rejected") return "拒否";
            if (state == "expired") return "期限切れ";
            if (state == "registered") return "登録済み";
            if (state == "confirmed") return "本人確認済み";
            return "確認中";
        }

        private void OpenBrowser(string address)
        {
            Process.Start(new ProcessStartInfo(address) { UseShellExecute = true });
        }

        private void RefreshButtons()
        {
            registerButton.Enabled = !busy && !registered && fingerprint != null;
            approveButton.Enabled = !busy && registered && windowsKeyReady && fingerprint != null;
            cancelButton.Enabled = busy && (registrationAttempt != null || approvalRequest != null);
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
        [STAThread]
        private static void Main(string[] arguments)
        {
            Uri origin;
            if (arguments.Length != 2 || !Uri.TryCreate(arguments[0], UriKind.Absolute, out origin)
                || origin.Scheme != Uri.UriSchemeHttp || origin.Host != "localhost"
                || arguments[1] != "demo-0096")
            {
                MessageBox.Show("WSL2 の確認サービスを確認できません。", "Orca", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new PublicationForm(origin.GetLeftPart(UriPartial.Authority), arguments[1]));
        }
    }
}
