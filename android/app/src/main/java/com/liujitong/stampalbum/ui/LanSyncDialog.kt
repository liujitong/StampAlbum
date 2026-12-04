package com.liujitong.stampalbum.ui

import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.liujitong.stampalbum.data.Office
import com.liujitong.stampalbum.data.Postmark
import com.liujitong.stampalbum.data.Repository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL

private val officeFieldLabels = linkedMapOf(
    "province" to "省", "city" to "市", "county" to "县", "sitename" to "网点名称",
    "zipcode" to "邮编", "jinrong" to "金融业务", "address" to "地址",
    "phone" to "电话", "time" to "营业时间", "site_suffix" to "名称后缀",
)
private val postmarkFieldLabels = linkedMapOf(
    "status_ri" to "日戳状态", "status_jing" to "景戳状态",
    "note" to "备注", "jing_information" to "景戳详情",
)

private data class LanPeer(val name: String, val ip: String, val port: Int)
private data class RemoteOffice(val uid: String, val fields: Map<String, String?>, val updatedAt: String?)
private data class RemotePostmark(
    val uid: String?, val officeUid: String, val fields: Map<String, String?>,
)
private data class FieldPair(val key: String, val label: String, val local: String, val remote: String)
private data class DiffGroup(
    val uid: String, val title: String, val region: String,
    val local: Office?, val remote: RemoteOffice?,
    val officeFields: List<FieldPair>, val postmarkFields: List<FieldPair>,
    val localPm: Postmark?, val remotePm: RemotePostmark?,
)

@Composable
fun LanSyncDialog(repo: Repository, onDismiss: () -> Unit, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val prefs = remember { context.getSharedPreferences("stampalbum", Context.MODE_PRIVATE) }
    var ip by remember { mutableStateOf(prefs.getString("lan_ip", "") ?: "") }
    var pin by remember { mutableStateOf("") }
    var peers by remember { mutableStateOf<List<LanPeer>>(emptyList()) }
    var connecting by remember { mutableStateOf(false) }
    var discovering by remember { mutableStateOf(false) }
    var token by remember { mutableStateOf<String?>(null) }
    var groups by remember { mutableStateOf<List<DiffGroup>>(emptyList()) }
    var stage by remember { mutableStateOf("未连接") }
    var error by remember { mutableStateOf("") }
    var done by remember { mutableStateOf(false) }
    val choices = remember { mutableStateMapOf<String, Int>() }


    fun discover() {
        if (discovering) return
        discovering = true
        error = ""
        scope.launch {
            val found = withContext(Dispatchers.IO) { discoverPeers() }
            peers = found
            discovering = false
            if (found.isNotEmpty() && ip.isBlank()) ip = found.first().ip
            if (found.isEmpty()) error = "未自动发现电脑，请确认同一 Wi-Fi 并手动输入电脑 IP（端口 8765）"
        }
    }

    fun connect() {
        var host = ip.trim().removePrefix("http://").substringBefore("/")
        if (host.count { it == ':' } == 1) host = host.substringBefore(":")
        if (host.isBlank()) { error = "请输入电脑 IP"; return }
        if (pin.length != 6) { error = "请输入电脑上显示的 6 位配对码"; return }
        connecting = true; error = ""; done = false
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    val handshake = httpPost("http://$host:8765/api/handshake", JSONObject().put("pin", pin), null)
                    val t = handshake.getString("token")
                    val snapshot = httpGet("http://$host:8765/api/snapshot", t)
                    t to snapshot
                }
                token = result.first
                val localOffices = withContext(Dispatchers.IO) { repo.allOffices() }
                val localPm = withContext(Dispatchers.IO) { repo.allPostmarks() }
                groups = withContext(Dispatchers.Default) {
                    buildDiffs(result.second, localOffices, localPm)
                }
                choices.clear()
                prefs.edit().putString("lan_ip", host).apply()
                stage = "已连接：找到 ${groups.size} 个差异网点"
            } catch (e: Exception) {
                error = e.message ?: "连接失败"
                stage = "连接失败"
            } finally {
                connecting = false
            }
        }
    }

    fun apply() {
        val t = token ?: return
        var host = ip.trim().removePrefix("http://").substringBefore("/")
        if (host.count { it == ':' } == 1) host = host.substringBefore(":")
        connecting = true; error = ""
        scope.launch {
            try {
                val report = withContext(Dispatchers.IO) {
                    val patch = buildPatch(groups, choices)
                    val response = if (patch.first.length() > 0 || patch.second.length() > 0) {
                        val body = JSONObject().put("offices", patch.first).put("postmarks", patch.second)
                        httpPost("http://$host:8765/api/apply", body, t)
                    } else JSONObject().put("offices", 0).put("postmarks", 0)

                    groups.forEach { group ->
                        if (group.onlyRemote()) {
                            if (choices[choiceKey(group.uid, "__record__")] == 1) {
                                val remote = group.remote ?: return@forEach
                                repo.applyLanOffice(group.uid, remote.fields, true)
                                group.remotePm?.let { pm ->
                                    repo.applyLanPostmark(group.uid, pm.uid, pm.fields, true)
                                }
                            }
                        } else if (!group.onlyLocal()) {
                            val officeFields = mutableMapOf<String, String?>()
                            val postmarkFields = mutableMapOf<String, String?>()
                            group.officeFields.forEach { field ->
                                if (choices[choiceKey(group.uid, field.key)] == 1) officeFields[field.key] = field.remote
                            }
                            group.postmarkFields.forEach { field ->
                                if (choices[choiceKey(group.uid, field.key)] == 1) postmarkFields[field.key] = field.remote
                            }
                            if (officeFields.isNotEmpty()) repo.applyLanOffice(group.uid, officeFields, false)
                            if (postmarkFields.isNotEmpty()) {
                                val pm = group.localPm
                                val full = pm == null && group.remotePm != null
                                val payload = if (full) group.remotePm!!.fields else postmarkFields
                                repo.applyLanPostmark(group.uid, group.remotePm?.uid, payload, full)
                            }
                        }
                    }
                    response
                }
                onChanged()
                done = true
                stage = "完成：电脑接收网点 ${report.optInt("offices")} 项、跑戳 ${report.optInt("postmarks")} 项"
            } catch (e: Exception) {
                error = e.message ?: "应用失败"
            } finally {
                connecting = false
            }
        }
    }

    Dialog(onDismissRequest = { if (!connecting) onDismiss() },
        properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 14.dp, bottom = 8.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("局域网互传", fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                        Text("同一 Wi-Fi · 只同步文字字段", fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    IconButton(onClick = onDismiss, enabled = !connecting) {
                        Icon(Icons.Outlined.Close, contentDescription = "关闭")
                    }
                }

                if (token == null) {
                    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text(stage, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        OutlinedTextField(ip, { ip = it }, label = { Text("电脑 IP") },
                            placeholder = { Text("例如 192.168.1.20") }, singleLine = true,
                            modifier = Modifier.fillMaxWidth())
                        OutlinedTextField(pin, { pin = it.filter { ch -> ch.isDigit() }.take(6) },
                            label = { Text("配对码（电脑上显示）") }, singleLine = true,
                            keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                            modifier = Modifier.fillMaxWidth())
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = { discover() }, enabled = !discovering) {
                                if (discovering) CircularProgressIndicator(Modifier.width(18.dp).height(18.dp), strokeWidth = 2.dp)
                                else Text("自动发现")
                            }
                            Button(onClick = { connect() }, enabled = !connecting, modifier = Modifier.weight(1f)) {
                                if (connecting) CircularProgressIndicator(Modifier.width(18.dp).height(18.dp), strokeWidth = 2.dp)
                                else Text("连接电脑")
                            }
                        }
                        if (peers.isNotEmpty()) {
                            Text("发现设备", fontSize = 12.sp, fontWeight = FontWeight.Medium)
                            peers.forEach { peer ->
                                Card(Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
                                    Row(Modifier.fillMaxWidth().padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                                        Column(Modifier.weight(1f)) {
                                            Text(peer.name, fontWeight = FontWeight.Medium)
                                            Text("${peer.ip}:8765", fontSize = 11.sp,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                                        }
                                        TextButton(onClick = { ip = peer.ip }) { Text("使用") }
                                    }
                                }
                            }
                        }
                        Text("步骤：电脑打开“局域网互传”并启动服务 → 手机连接同一 Wi-Fi → 输入电脑显示的 6 位配对码 → 逐项选择覆盖方向。",
                            fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text("电脑有多个网卡时，请在电脑端选择与手机同一 Wi-Fi 的网卡；自动发现失败时手动输入该网卡 IP。互传不包含戳图，戳图请用同步包。",
                            fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
                    }
                } else if (done) {
                    Column(Modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.Center,
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        Text("互传完成", fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
                        Text(stage, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(top = 8.dp))
                        Button(onClick = { onDismiss() }, modifier = Modifier.padding(top = 20.dp)) { Text("关闭") }
                    }
                } else {
                    Column(Modifier.fillMaxSize()) {
                        Text(stage, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(horizontal = 16.dp))
                        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())
                            .padding(horizontal = 16.dp, vertical = 6.dp),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = {
                                groups.forEach { g ->
                                    if (g.onlyRemote()) choices[choiceKey(g.uid, "__record__")] = 1
                                    else if (g.onlyLocal()) choices[choiceKey(g.uid, "__record__")] = 2
                                    else g.officeFields.forEach { choices[choiceKey(g.uid, it.key)] = 1 }
                                }
                            }) { Text("全部电脑→手机") }
                            OutlinedButton(onClick = {
                                groups.forEach { g ->
                                    if (g.onlyLocal()) choices[choiceKey(g.uid, "__record__")] = 2
                                    else g.officeFields.forEach { choices[choiceKey(g.uid, it.key)] = 2 }
                                }
                            }) { Text("全部手机→电脑") }
                            TextButton(onClick = { choices.clear() }) { Text("全部不传") }
                        }
                        LazyColumn(Modifier.weight(1f).fillMaxWidth(),
                            contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (groups.isEmpty()) {
                                item { EmptyHint("两端数据完全一致，没有需要互传的字段。") }
                            }
                            items(groups, key = { it.uid }) { group -> DiffCard(group, choices) }
                        }
                        Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text("已选择 ${choices.count { it.value != 0 }} 项", fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
                            Button(onClick = { apply() }, enabled = !connecting && choices.any { it.value != 0 }) {
                                if (connecting) CircularProgressIndicator(Modifier.width(18.dp).height(18.dp), strokeWidth = 2.dp)
                                else Text("应用互传")
                            }
                        }
                        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error,
                            fontSize = 12.sp, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
                    }
                }
            }
        }
    }
}

private fun choiceKey(uid: String, field: String) = "$uid|$field"

private fun DiffGroup.onlyRemote() = local == null && remote != null
private fun DiffGroup.onlyLocal() = local != null && remote == null

@Composable
private fun DiffCard(group: DiffGroup, choices: MutableMap<String, Int>) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(group.title, fontWeight = FontWeight.SemiBold, fontSize = 15.sp,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(group.region, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (group.onlyRemote() || group.onlyLocal()) {
                val recordChoice = choices[choiceKey(group.uid, "__record__")] ?: 0
                Text(if (group.onlyRemote()) "仅电脑有这条网点" else "仅手机有这条网点",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    FilterChip(selected = recordChoice == 0, onClick = { choices[choiceKey(group.uid, "__record__")] = 0 },
                        label = { Text("不传", fontSize = 11.sp) })
                    FilterChip(selected = recordChoice == 1, onClick = { choices[choiceKey(group.uid, "__record__")] = 1 },
                        label = { Text("复制到手机", fontSize = 11.sp) })
                    FilterChip(selected = recordChoice == 2, onClick = { choices[choiceKey(group.uid, "__record__")] = 2 },
                        label = { Text("上传到电脑", fontSize = 11.sp) })
                }
            } else {
                group.officeFields.forEach { field -> FieldRow(group.uid, field, choices) }
                if (group.postmarkFields.isNotEmpty()) {
                    Text("跑戳记录", fontSize = 12.sp, fontWeight = FontWeight.Medium,
                        modifier = Modifier.padding(top = 4.dp))
                    group.postmarkFields.forEach { field -> FieldRow(group.uid, field, choices) }
                }
            }
        }
    }
}

@Composable
private fun FieldRow(uid: String, field: FieldPair, choices: MutableMap<String, Int>) {
    val choice = choices[choiceKey(uid, field.key)] ?: 0
    Column(Modifier.fillMaxWidth().padding(top = 3.dp)) {
        Text(field.label, fontSize = 12.sp, fontWeight = FontWeight.Medium)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Column(Modifier.weight(1f)) {
                Text("手机", fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(field.local.ifBlank { "（空）" }, fontSize = 11.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
            Column(Modifier.weight(1f)) {
                Text("电脑", fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(field.remote.ifBlank { "（空）" }, fontSize = 11.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            FilterChip(selected = choice == 0, onClick = { choices[choiceKey(uid, field.key)] = 0 },
                label = { Text("不传", fontSize = 10.sp) })
            FilterChip(selected = choice == 1, onClick = { choices[choiceKey(uid, field.key)] = 1 },
                label = { Text("电脑→手机", fontSize = 10.sp) })
            FilterChip(selected = choice == 2, onClick = { choices[choiceKey(uid, field.key)] = 2 },
                label = { Text("手机→电脑", fontSize = 10.sp) })
        }
    }
}

private fun officeValue(office: Office, key: String): String = when (key) {
    "province" -> office.province.orEmpty(); "city" -> office.city.orEmpty()
    "county" -> office.county.orEmpty(); "sitename" -> office.sitename.orEmpty()
    "zipcode" -> office.zipcode.orEmpty(); "jinrong" -> office.jinrong.orEmpty()
    "address" -> office.address.orEmpty(); "phone" -> office.phone.orEmpty()
    "time" -> office.time.orEmpty(); "site_suffix" -> office.suffix.orEmpty()
    else -> ""
}

private fun postmarkValue(pm: Postmark?, key: String): String = when (key) {
    "status_ri" -> if ((pm?.statusRi ?: 0) == 1) "已集" else "未集"
    "status_jing" -> when (pm?.statusJing ?: 0) { 1 -> "已集"; 2 -> "本局无景戳"; else -> "未集" }
    "note" -> pm?.note.orEmpty(); "jing_information" -> pm?.jingInfo.orEmpty()
    else -> ""
}

private fun buildDiffs(snapshot: JSONObject, localOffices: List<Office>, localPms: List<Postmark>): List<DiffGroup> {
    val localMap = localOffices.associateBy { it.uid }
    val localPmMap = localPms.filter { !it.officeUid.isNullOrBlank() }.associateBy { it.officeUid!! }
    val remoteMap = mutableMapOf<String, RemoteOffice>()
    val remotePmMap = mutableMapOf<String, RemotePostmark>()
    val offices = snapshot.optJSONArray("offices") ?: JSONArray()
    for (i in 0 until offices.length()) {
        val obj = offices.getJSONObject(i)
        val uid = obj.optString("uid")
        if (uid.isBlank()) continue
        val fields = mutableMapOf<String, String?>()
        officeFieldLabels.keys.forEach { key -> fields[key] = if (obj.isNull(key)) null else obj.optString(key) }
        remoteMap[uid] = RemoteOffice(uid, fields, obj.optString("updated_at"))
    }
    val pms = snapshot.optJSONArray("postmarks") ?: JSONArray()
    for (i in 0 until pms.length()) {
        val obj = pms.getJSONObject(i)
        val officeUid = obj.optString("office_uid")
        if (officeUid.isBlank()) continue
        val fields = mutableMapOf<String, String?>()
        postmarkFieldLabels.keys.forEach { key -> fields[key] = if (obj.isNull(key)) null else obj.optString(key) }
        remotePmMap[officeUid] = RemotePostmark(obj.optString("uid").ifBlank { null }, officeUid, fields)
    }

    val groups = mutableListOf<DiffGroup>()
    val allUids = (localMap.keys + remoteMap.keys).toSortedSet()
    allUids.forEach { uid ->
        val local = localMap[uid]
        val remote = remoteMap[uid]
        if (local != null && remote == null) {
            groups.add(DiffGroup(uid, local.sitename ?: "未命名网点", local.region, local, null,
                emptyList(), emptyList(), localPmMap[uid], null))
        } else if (local == null && remote != null) {
            groups.add(DiffGroup(uid, remote.fields["sitename"].orEmpty().ifBlank { "未命名网点" },
                listOfNotNull(remote.fields["province"], remote.fields["city"], remote.fields["county"]).joinToString(" "),
                null, remote, emptyList(), emptyList(), null, remotePmMap[uid]))
        } else if (local != null && remote != null) {
            val officeFields = officeFieldLabels.mapNotNull { (key, label) ->
                val l = officeValue(local, key)
                val r = remote.fields[key].orEmpty()
                if (l != r) FieldPair(key, label, l, r) else null
            }
            val localPm = localPmMap[uid]
            val remotePm = remotePmMap[uid]
            val postmarkFields = if (localPm != null && remotePm != null) {
                postmarkFieldLabels.mapNotNull { (key, label) ->
                    val l = postmarkValue(localPm, key)
                    val r = when (key) {
                        "status_ri" -> if (remotePm.fields[key] == "1") "已集" else "未集"
                        "status_jing" -> when (remotePm.fields[key]) { "1" -> "已集"; "2" -> "本局无景戳"; else -> "未集" }
                        else -> remotePm.fields[key].orEmpty()
                    }
                    if (l != r) FieldPair(key, label, l, r) else null
                }
            } else emptyList()
            if (officeFields.isNotEmpty() || postmarkFields.isNotEmpty()) {
                groups.add(DiffGroup(uid, local.sitename ?: "未命名网点", local.region, local, remote,
                    officeFields, postmarkFields, localPm, remotePm))
            }
        }
    }
    return groups
}

private fun buildPatch(groups: List<DiffGroup>, choices: Map<String, Int>): Pair<JSONArray, JSONArray> {
    val offices = JSONArray()
    val postmarks = JSONArray()
    groups.forEach { group ->
        if (group.onlyLocal()) {
            if (choices["${group.uid}|__record__"] == 2) {
                val local = group.local ?: return@forEach
                val fields = JSONObject()
                officeFieldLabels.keys.forEach { key -> fields.put(key, officeValue(local, key)) }
                offices.put(JSONObject().put("uid", group.uid).put("mode", "full").put("fields", fields))
                if (group.localPm != null) {
                    val pmFields = JSONObject()
                    postmarkFieldLabels.keys.forEach { key -> pmFields.put(key, rawPmValue(group.localPm, key)) }
                    postmarks.put(JSONObject().put("uid", group.localPm.uid).put("office_uid", group.uid)
                        .put("mode", "full").put("fields", pmFields))
                }
            }
            return@forEach
        }
        if (group.onlyRemote()) return@forEach
        val patch = JSONObject()
        group.officeFields.forEach { field ->
            if (choices["${group.uid}|${field.key}"] == 2) patch.put(field.key, field.local)
        }
        if (patch.length() > 0) {
            offices.put(JSONObject().put("uid", group.uid).put("mode", "patch").put("fields", patch))
        }
        val pmPatch = JSONObject()
        group.postmarkFields.forEach { field ->
            if (choices["${group.uid}|${field.key}"] == 2) pmPatch.put(field.key, rawPmValue(group.localPm, field.key))
        }
        if (pmPatch.length() > 0 && group.remotePm != null) {
            postmarks.put(JSONObject().put("uid", group.remotePm.uid).put("office_uid", group.uid)
                .put("mode", "patch").put("fields", pmPatch))
        }
    }
    return offices to postmarks
}

private fun rawPmValue(pm: Postmark?, key: String): String = when (key) {
    "status_ri" -> (pm?.statusRi ?: 0).toString()
    "status_jing" -> (pm?.statusJing ?: 0).toString()
    "note" -> pm?.note.orEmpty(); "jing_information" -> pm?.jingInfo.orEmpty()
    else -> ""
}

private fun discoverPeers(): List<LanPeer> {
    val result = mutableListOf<LanPeer>()
    try {
        DatagramSocket().use { socket ->
            socket.broadcast = true
            socket.soTimeout = 1500
            val data = "STAMPALBUM_DISCOVER".toByteArray()
            socket.send(DatagramPacket(data, data.size, InetAddress.getByName("255.255.255.255"), 8766))
            val end = System.currentTimeMillis() + 1500
            while (System.currentTimeMillis() < end) {
                val buffer = ByteArray(1024)
                val packet = DatagramPacket(buffer, buffer.size)
                try { socket.receive(packet) } catch (_: Exception) { break }
                val text = String(packet.data, 0, packet.length, Charsets.UTF_8)
                val json = runCatching { JSONObject(text) }.getOrNull() ?: continue
                if (json.optString("app") != "StampAlbum") continue
                val peer = LanPeer(json.optString("device"), json.optString("ip"), json.optInt("port", 8765))
                if (result.none { it.ip == peer.ip }) result.add(peer)
            }
        }
    } catch (_: Exception) {
    }
    return result
}

private fun httpPost(url: String, body: JSONObject, token: String?): JSONObject {
    val conn = URL(url).openConnection() as HttpURLConnection
    return try {
        conn.requestMethod = "POST"
        conn.doOutput = true
        conn.connectTimeout = 5000
        conn.readTimeout = 30000
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        token?.let { conn.setRequestProperty("X-Auth", it) }
        conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.bufferedReader(Charsets.UTF_8)?.use(BufferedReader::readText).orEmpty()
        val json = runCatching { JSONObject(text) }.getOrElse { JSONObject().put("error", text) }
        if (code !in 200..299) throw IllegalStateException(json.optString("error").ifBlank { "HTTP $code" })
        json
    } finally {
        conn.disconnect()
    }
}

private fun httpGet(url: String, token: String): JSONObject {
    val conn = URL(url).openConnection() as HttpURLConnection
    return try {
        conn.requestMethod = "GET"
        conn.connectTimeout = 5000
        conn.readTimeout = 60000
        conn.setRequestProperty("X-Auth", token)
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.bufferedReader(Charsets.UTF_8)?.use(BufferedReader::readText).orEmpty()
        val json = runCatching { JSONObject(text) }.getOrElse { JSONObject().put("error", text) }
        if (code !in 200..299) throw IllegalStateException(json.optString("error").ifBlank { "HTTP $code" })
        json
    } finally {
        conn.disconnect()
    }
}