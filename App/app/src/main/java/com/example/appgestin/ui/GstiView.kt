package com.example.appgestin.ui

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import com.example.appgestin.model.LocalProfile
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.health.connect.client.PermissionController
import androidx.health.connect.client.HealthConnectClient
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.appgestin.R
import com.example.appgestin.controller.AppState
import com.example.appgestin.controller.GstiController
import com.example.appgestin.controller.Page
import com.example.appgestin.model.EmaPrompt
import com.example.appgestin.model.ApiException
import com.example.appgestin.model.CHAT_MESSAGE_LIMIT
import com.example.appgestin.model.ChatHistoryPage
import com.example.appgestin.model.ChatMessage
import com.example.appgestin.model.ChatStatus
import java.util.UUID
import com.example.appgestin.model.HealthConnectCollector
import com.example.appgestin.model.StudyRequestStatus
import com.example.appgestin.model.Questionnaire
import com.example.appgestin.model.Questionnaires
import com.example.appgestin.model.StudyInstrument
import com.example.appgestin.model.StudyMetric
import com.example.appgestin.model.isAvailable
import com.example.appgestin.model.timestampNow

import androidx.activity.compose.BackHandler
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import androidx.compose.foundation.Canvas
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.core.content.ContextCompat
import android.content.pm.PackageManager

private val ink = Color(0xFF122343)
private val muted = Color(0xFF61718B)
private val indigo = Color(0xFF0866D9)
private val teal = Color(0xFF358FEF)
private val glassShape = RoundedCornerShape(26.dp)

@Composable
fun GstiView(state: AppState, controller: GstiController) {
    var chatOpen by rememberSaveable { mutableStateOf(false) }
    val activity = LocalActivity.current
    val mainPage = state.page != Page.Login && state.page != Page.Register
    LaunchedEffect(state.page) { if (!mainPage || state.page == Page.CheckIn) chatOpen = false }
    BackHandler(state.page == Page.Register || mainPage && (chatOpen || state.page != Page.Home)) {
        chatOpen = false
        when (state.page) {
            Page.Register -> controller.showLogin()
            Page.Smartwatch -> controller.closeSmartwatch()
            else -> controller.goHome()
        }
    }
    Box(Modifier.fillMaxSize().background(Brush.linearGradient(listOf(Color(0xFFF9FCFF), Color(0xFFE4F2FF))))) {
        Canvas(Modifier.fillMaxSize()) {
            drawCircle(Color(0x1870B8FF), radius = size.width * .69f, center = Offset(size.width * 1.08f, size.height * .04f))
            drawCircle(Color(0x1470B8FF), radius = size.width * .85f, center = Offset(-size.width * .45f, size.height * .60f))
            drawCircle(Color(0x1270B8FF), radius = size.width * .72f, center = Offset(size.width * 1.05f, size.height * .91f))
        }
        Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().imePadding()) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 22.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Image(
                    painter = painterResource(R.drawable.safe_logo),
                    contentDescription = null,
                    modifier = Modifier.size(40.dp).clip(RoundedCornerShape(10.dp))
                )
                Spacer(Modifier.width(10.dp))
                Text("Safe", color = indigo, fontWeight = FontWeight.Bold, fontSize = 24.sp,
                    modifier = Modifier.weight(1f))
                if (mainPage) {
                    Spacer(Modifier.width(8.dp))
                    ProfileAvatar(state.profile, 38, { chatOpen = false; controller.showSettings() })
                }
            }
            key(state.page, chatOpen) {
                val pageScroll = rememberScrollState()
                val uiScope = rememberCoroutineScope()
                Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(pageScroll)
                    .padding(horizontal = 20.dp).padding(top = 10.dp, bottom = 22.dp)) {
                    if (chatOpen && mainPage) {
                        ChatPage(
                            controller, pageScroll, state.studyParticipant,
                            onResources = { chatOpen = false; controller.showResources() },
                            onStudyRequest = { chatOpen = false; controller.showStudyRequest() },
                        )
                    } else when (state.page) {
                        Page.Login, Page.Register -> AccountPage(
                            creating = state.page == Page.Register,
                            busy = state.busy,
                            error = state.error,
                            onSubmit = if (state.page == Page.Register) controller::register else controller::login,
                            onGoogle = activity?.let { { controller.loginWithGoogle(it) } },
                            onChangeMode = if (state.page == Page.Register) controller::showLogin else controller::showRegistration,
                        )
                        Page.Home -> HomeScreen(state, controller) { chatOpen = true }
                        Page.Study -> CatalogScreen(state, controller::openQuestionnaire, controller::showStudy)
                        Page.StudyRequest -> StudyRequestPage(state, controller)
                        Page.Questionnaire -> QuestionnairePage(state.selectedQuestionnaire, state.busy,
                            state.error, state.studyParticipant, controller::submitQuestionnaire, controller::showResources,
                            { uiScope.launch { pageScroll.animateScrollTo(0) } })
                        Page.CheckIn -> CheckInPage(state.selectedPrompt, state.busy, state.error, state.studyParticipant,
                            controller::submitCheckIn, controller::showResources)
                        Page.Health -> HealthPage(state, controller)
                        Page.Smartwatch -> SmartwatchPage(state, controller)
                        Page.Resources -> {
                            if (state.error != null) Message(state.error)
                            if (state.notice != null) Message(state.notice, true)
                            if (state.hasPendingResponse) {
                                MainButton("Reintentar envío pendiente", !state.busy, controller::retryPending)
                                Spacer(Modifier.height(14.dp))
                            }
                            ResourcesPage(controller::goHome)
                        }
                        Page.Settings -> ProfileScreen(state, controller)
                    }
                }
            }
            if (mainPage) {
                Row(Modifier.padding(horizontal = 12.dp, vertical = 6.dp).fillMaxWidth()
                    .shadow(14.dp, glassShape, ambientColor = Color(0x33729AC4), spotColor = Color(0x33729AC4))
                    .clip(glassShape).background(Color.White.copy(alpha = .78f))
                    .border(1.dp, Color.White, glassShape).padding(horizontal = 5.dp, vertical = 7.dp)) {
                    NavItem("Inicio", "home", !chatOpen && state.page == Page.Home, Modifier.weight(1f)) { chatOpen = false; controller.goHome() }
                    NavItem("Cuestionarios", "form", !chatOpen && state.page in listOf(Page.Study, Page.Questionnaire), Modifier.weight(1f)) { chatOpen = false; controller.showStudy() }
                    NavItem("Chat", "chat", chatOpen, Modifier.weight(1f)) { chatOpen = true }
                    NavItem("Perfil", "profile", !chatOpen && state.page in listOf(Page.Settings, Page.Smartwatch), Modifier.weight(1f)) { chatOpen = false; controller.showSettings() }
                }
            }
        }
    }
}

@Composable
private fun NavItem(label: String, icon: String, selected: Boolean, modifier: Modifier, action: () -> Unit) {
    Column(modifier.clip(RoundedCornerShape(20.dp)).background(if (selected) Color(0xFFDDEEFF) else Color.Transparent)
        .clickable(onClick = action).padding(vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        SafeIcon(icon, if (selected) indigo else muted, Modifier.size(23.dp))
        Spacer(Modifier.height(4.dp))
        Text(label, color = if (selected) indigo else muted, fontSize = 10.sp, maxLines = 1,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal)
    }
}

/** Frosted surface over the pale blue background, with a white rim and diffuse relief. */
@Composable
private fun Glass(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Box(modifier.shadow(13.dp, glassShape, ambientColor = Color(0x247CA9D2), spotColor = Color(0x247CA9D2))
        .clip(glassShape).background(Brush.linearGradient(listOf(Color.White.copy(alpha = .83f), Color(0x99ECF6FF))))
        .border(1.dp, Color.White.copy(alpha = .96f), glassShape).padding(18.dp)) { content() }
}

@Composable
private fun MainButton(label: String, enabled: Boolean = true, onClick: () -> Unit) {
    Box(Modifier.fillMaxWidth().heightIn(min = 50.dp).shadow(if (enabled) 9.dp else 0.dp, RoundedCornerShape(25.dp),
        ambientColor = Color(0x44528DD0), spotColor = Color(0x44528DD0)).clip(RoundedCornerShape(25.dp))
        .background(Brush.verticalGradient(if (enabled) listOf(Color(0xFF51A5FA), indigo) else listOf(Color(0xFFD8E4F0), Color(0xFFCCDCEB))))
        .border(1.dp, Color.White.copy(alpha = .65f), RoundedCornerShape(25.dp))
        .clickable(enabled = enabled, onClick = onClick).padding(horizontal = 20.dp, vertical = 15.dp), contentAlignment = Alignment.Center) {
        Text(label, color = if (enabled) Color.White else muted, fontWeight = FontWeight.SemiBold,
            fontSize = 14.sp, textAlign = TextAlign.Center)
    }
}

@Composable
private fun SoftAction(label: String, modifier: Modifier = Modifier, action: () -> Unit) {
    Box(modifier.shadow(8.dp, RoundedCornerShape(22.dp), ambientColor = Color(0x337AA6D0), spotColor = Color(0x337AA6D0))
        .clip(RoundedCornerShape(22.dp)).background(Brush.verticalGradient(listOf(Color(0xFFF8FCFF), Color(0xFFDDEEFF))))
        .border(1.dp, Color.White, RoundedCornerShape(22.dp)).clickable(onClick = action)
        .padding(horizontal = 17.dp, vertical = 14.dp), contentAlignment = Alignment.Center) {
        Text(label, color = indigo, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, textAlign = TextAlign.Center)
    }
}

@Composable
private fun IconTile(icon: String, size: Int = 52, onClick: (() -> Unit)? = null) {
    Box(Modifier.size(size.dp).shadow(7.dp, RoundedCornerShape((size / 3).dp),
        ambientColor = Color(0x33789FC4), spotColor = Color(0x33789FC4))
        .clip(RoundedCornerShape((size / 3).dp)).background(Brush.linearGradient(listOf(Color.White, Color(0xFFD9ECFF))))
        .border(1.dp, Color.White, RoundedCornerShape((size / 3).dp))
        .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier), contentAlignment = Alignment.Center) {
        SafeIcon(icon, indigo, Modifier.size((size * .50f).dp))
    }
}

/** Small, consistent outlined symbols; no emoji glyphs or platform-dependent artwork. */
@Composable
private fun SafeIcon(kind: String, color: Color = indigo, modifier: Modifier = Modifier.size(24.dp)) {
    Canvas(modifier.semantics { contentDescription = kind }) {
        val u = size.width / 24f
        fun line(x: Float, y: Float, xx: Float, yy: Float) = drawLine(color, Offset(x*u,y*u), Offset(xx*u,yy*u), 1.6f*u, StrokeCap.Round)
        fun circle(x: Float,y: Float,r: Float) = drawCircle(color,r*u,Offset(x*u,y*u),style=Stroke(1.6f*u))
        fun path(vararg pts: Pair<Float,Float>) {
            val p = Path(); pts.forEachIndexed { i, pt -> if(i==0) p.moveTo(pt.first*u,pt.second*u) else p.lineTo(pt.first*u,pt.second*u) }
            drawPath(p,color,style=Stroke(1.6f*u,cap=StrokeCap.Round))
        }
        when(kind) {
            "home" -> path(3f to 11f,12f to 3f,21f to 11f,21f to 21f,15f to 21f,15f to 14f,9f to 14f,9f to 21f,3f to 21f,3f to 11f)
            "profile", "people" -> { circle(12f,7f,4f); drawArc(color,180f,180f,false,Offset(3*u,14*u),Size(18*u,14*u),style=Stroke(1.6f*u)); if(kind=="people") {circle(3f,9f,2f);circle(21f,9f,2f)} }
            "chat" -> { drawRoundRect(color,Offset(3*u,3*u),Size(18*u,14*u),CornerRadius(5*u),style=Stroke(1.6f*u)); path(8f to 17f,5f to 21f,5f to 16f) }
            "heart" -> { val p=Path(); p.moveTo(12*u,21*u); p.cubicTo(-5*u,10*u,4*u,-3*u,12*u,6*u); p.cubicTo(20*u,-3*u,29*u,10*u,12*u,21*u); drawPath(p,color,style=Stroke(1.6f*u)) }
            "moon" -> { val p=Path();p.moveTo(16*u,3*u);p.cubicTo(-1*u,-1*u,-2*u,25*u,19*u,20*u);p.cubicTo(9*u,20*u,6*u,9*u,16*u,3*u);drawPath(p,color,style=Stroke(1.6f*u)) }
            "arrow" -> {line(4f,12f,20f,12f);path(14f to 6f,20f to 12f,14f to 18f)}
            "clock" -> {circle(12f,12f,9f);path(12f to 6f,12f to 12f,16f to 14f)}
            "help" -> {circle(12f,12f,9f);circle(12f,12f,5f);line(6f,6f,8f,8f);line(16f,16f,18f,18f);line(6f,18f,8f,16f);line(16f,8f,18f,6f)}
            "steps" -> {path(7f to 3f,4f to 10f,4f to 18f,20f to 18f,20f to 14f,12f to 11f,7f to 3f);line(5f,21f,21f,21f)}
            "book" -> {path(12f to 5f,3f to 3f,3f to 20f,12f to 22f,21f to 20f,21f to 3f,12f to 5f,12f to 22f)}
            "link" -> {circle(8f,14f,5f);circle(16f,8f,5f);line(8f,14f,16f,8f)}
            "send" -> path(3f to 3f,22f to 12f,3f to 21f,7f to 12f,3f to 3f,22f to 12f,7f to 12f)
            else -> {drawRoundRect(color,Offset(5*u,2*u),Size(14*u,20*u),CornerRadius(2*u),style=Stroke(1.6f*u));line(9f,8f,15f,8f);line(9f,12f,15f,12f);line(9f,16f,13f,16f)}
        }
    }
}

@Composable
private fun Heading(title: String, subtitle: String) {
    Text(title, color = ink, fontSize = 28.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold)
    Spacer(Modifier.height(8.dp))
    Text(subtitle, color = muted, fontSize = 14.sp, lineHeight = 21.sp)
    Spacer(Modifier.height(22.dp))
}

@Composable
private fun Message(text: String, good: Boolean = false) {
    Text(text, color = if(good) indigo else Color(0xFFAB415A), fontSize = 12.sp,
        lineHeight = 18.sp, modifier = Modifier.padding(vertical = 8.dp))
}

@Composable
private fun HomeScreen(state: AppState, c: GstiController, onChat: () -> Unit) {
    val firstName = state.profile.name.substringBefore(' ')
    Heading(if (firstName.isBlank()) "Hola" else "Hola, $firstName", "¿Cómo te sientes hoy?")
    Glass(Modifier.fillMaxWidth()) {
        Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Check-in diario", color=ink,fontSize=22.sp,fontWeight=FontWeight.Bold)
                    Text(if (state.studyParticipant) "Tómate un momento para registrar cómo te sientes hoy."
                        else "Tómate un momento para reflexionar sobre cómo te sientes hoy.",
                        color=muted,fontSize=13.sp,lineHeight=20.sp,modifier=Modifier.padding(top=8.dp))
                }
                Spacer(Modifier.width(12.dp)); IconTile("form", 54)
            }
            Spacer(Modifier.height(18.dp))
            MainButton(if (state.studyParticipant) "Registrar mi estado de ánimo" else "Hacer mi check-in",
                !state.hasPendingResponse) {c.openCheckIn(null)}
        }
    }
    if(state.notice!=null) Message(state.notice,true)
    if(state.error!=null) Message(state.error)
    if(state.hasPendingResponse) {Spacer(Modifier.height(12.dp));MainButton("Reintentar envío pendiente", !state.busy,c::retryPending)}
    Spacer(Modifier.height(16.dp))
    Row(horizontalArrangement=Arrangement.spacedBy(12.dp)) {
        QuickCard("Cuestionarios","Explora herramientas para conocerte mejor.","form",Modifier.weight(1f),c::showStudy)
        QuickCard("Chat de apoyo","Un espacio para hablar de cómo te sientes.","chat",Modifier.weight(1f),onChat)
    }
    Spacer(Modifier.height(16.dp))
    Glass(Modifier.fillMaxWidth()) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Cuidar de ti\ntambién es progreso.",color=ink,fontSize=19.sp,lineHeight=25.sp,fontWeight=FontWeight.Bold)
                Text("Pequeños pasos, grandes cambios.",color=muted,fontSize=12.sp,modifier=Modifier.padding(top=8.dp))
            }
            SafeIcon("heart",Color(0xFF6BAAEB),Modifier.size(45.dp))
        }
    }
    Spacer(Modifier.height(16.dp))
    Row(horizontalArrangement=Arrangement.spacedBy(12.dp)) {
        if (state.studyParticipant) SoftAction("Datos de salud",Modifier.weight(1f),c::showHealth)
        else SoftAction("Solicitar participar",Modifier.weight(1f),c::showStudyRequest)
        SoftAction("Recursos de ayuda",Modifier.weight(1f),c::showResources)
    }
    TextButton(onClick=c::refresh,enabled=!state.busy) {
        Text(when {
            state.busy -> "Actualizando…"
            state.studyParticipant -> "Actualizar avisos y conexión"
            else -> "Actualizar cuestionarios"
        })
    }
    if(state.prompts.isNotEmpty()) {
        Spacer(Modifier.height(22.dp)); Text("Tus avisos",color=ink,fontSize=18.sp,fontWeight=FontWeight.Bold)
        state.prompts.forEach { prompt ->
            Spacer(Modifier.height(10.dp));Glass(Modifier.fillMaxWidth().clickable(enabled=prompt.isAvailable()){c.openCheckIn(prompt)}) {
                Text("Check-in diario · ${displayTime(prompt.scheduledAt)}",color=ink,fontSize=13.sp)
            }
        }
    }
}

@Composable
private fun QuickCard(title:String,description:String,icon:String,modifier:Modifier,onClick:()->Unit) {
    Glass(modifier.clickable(onClick=onClick)) {
        Column {
            IconTile(icon,42);Spacer(Modifier.height(15.dp))
            Text(title,color=ink,fontSize=16.sp,fontWeight=FontWeight.Bold)
            Text(description,color=muted,fontSize=12.sp,lineHeight=18.sp,modifier=Modifier.padding(top=7.dp).heightIn(min=54.dp))
            Spacer(Modifier.height(14.dp));SafeIcon("arrow",modifier=Modifier.size(22.dp).align(Alignment.End))
        }
    }
}

@Composable
private fun CatalogScreen(state:AppState,onOpen:(String)->Unit,onRefresh:()->Unit) {
    Heading("Cuestionarios", if (state.studyParticipant)
        "Herramientas breves para conocer cómo te sientes. Responde cuando te lo indique el equipo."
        else "Ejercicios de reflexión. Las respuestas se descartan al finalizar.")
    Row(Modifier.fillMaxWidth(), verticalAlignment=Alignment.CenterVertically) {
        Text(if(state.catalogFromServer) "Preguntas del backend" else "Preguntas guardadas en el teléfono",
            color=muted,fontSize=11.sp,modifier=Modifier.weight(1f))
        TextButton(onClick=onRefresh,enabled=!state.busy){Text("Actualizar")}
    }
    if(state.busy) LinearProgressIndicator(modifier=Modifier.fillMaxWidth().padding(bottom=12.dp))
    val descriptions=mapOf("PHQ9" to "Síntomas depresivos", "GAD7" to "Ansiedad", "ULS6" to "Soledad percibida · 6 ítems",
        "CSSRS_SCREEN" to "Cuestionario del estudio")
    val titles=mapOf("PHQ9" to "PHQ-9","GAD7" to "GAD-7","ULS6" to "ULS-6","CSSRS_SCREEN" to "C-SSRS")
    state.questionnaires.forEach { q ->
        Glass(Modifier.fillMaxWidth()) {
            Column {
                Row(verticalAlignment=Alignment.CenterVertically) {
                    IconTile(if(q.code == "ULS6") "people" else "form",42);Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(titles[q.code] ?: q.code,color=ink,fontSize=17.sp,fontWeight=FontWeight.Bold)
                        Text(descriptions[q.code] ?: q.title,color=muted,fontSize=11.sp,lineHeight=15.sp,modifier=Modifier.padding(top=4.dp))
                    }
                    Spacer(Modifier.width(8.dp))
                    SoftAction("Abrir") {if(!state.busy && !state.hasPendingResponse)onOpen(q.code)}
                }
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment=Alignment.CenterVertically) {
                    SafeIcon("clock",muted,Modifier.size(14.dp));Spacer(Modifier.width(6.dp))
                    Text("${q.items.count { !it.optional }} preguntas" + if(q.items.any { it.optional }) " + impacto opcional" else "",color=muted,fontSize=11.sp)
                }
            }
        }
        Spacer(Modifier.height(14.dp))
    }
    if(state.error!=null) Message(state.error)
    if(state.hasPendingResponse) Message("Confirma el envío pendiente desde el inicio para responder otro cuestionario.")
    if(state.questionnaires.isEmpty() && !state.busy) {
        Glass(Modifier.fillMaxWidth()) {
            Text("Aún no se descargaron las preguntas. Pulsa Actualizar para obtener PHQ-9, GAD-7, ULS-6 y C-SSRS del servidor.",
                color=muted,fontSize=13.sp,lineHeight=20.sp)
        }
    }
}

@Composable
private fun QuestionnairePage(q:Questionnaire?,busy:Boolean,error:String?,studyParticipant:Boolean,
    onSubmit:(List<Int>,String)->Unit,onResources:()->Unit,onStepChanged:()->Unit) {
    if(q==null)return
    var index by rememberSaveable(q.code,q.version){mutableIntStateOf(0)}
    var answers by rememberSaveable(q.code,q.version){mutableStateOf(List(q.items.size){-1})}
    val startedAt=remember(q.code,q.version){timestampNow()}
    val visible=q.visibleIndices(answers)
    val item=q.items[index]
    val position=visible.indexOf(index)
    val last=position==visible.lastIndex
    val canAdvance=item.optional || item.options.any {it.value==answers[index]}
    Text(q.title,color=ink,fontSize=19.sp,lineHeight=26.sp,fontWeight=FontWeight.Bold)
    Spacer(Modifier.height(18.dp))
    Glass(Modifier.fillMaxWidth()) {
        Column {
            Text("Pregunta ${position+1} de ${visible.size}" + if(item.optional) " · Opcional" else "",color=muted,fontSize=12.sp)
            Spacer(Modifier.height(10.dp))
            LinearProgressIndicator(progress={(position+1).toFloat()/visible.size},modifier=Modifier.fillMaxWidth().height(6.dp).clip(CircleShape),color=teal,trackColor=Color.White,drawStopIndicator={})
        }
    }
    Spacer(Modifier.height(18.dp))
    Glass(Modifier.fillMaxWidth()) {
        Column {
            IconTile("form",44);Spacer(Modifier.height(16.dp))
            Text(item.text,color=ink,fontSize=21.sp,lineHeight=29.sp,fontWeight=FontWeight.Bold)
            Text(item.timeFrame.ifBlank {q.introduction},color=muted,fontSize=12.sp,lineHeight=18.sp,modifier=Modifier.padding(top=10.dp,bottom=18.dp))
            item.options.forEach { option ->
                val selected=answers[index]==option.value
                Row(Modifier.fillMaxWidth().padding(bottom=9.dp).shadow(if(selected) 5.dp else 2.dp,RoundedCornerShape(18.dp))
                    .clip(RoundedCornerShape(18.dp)).background(if(selected)Color(0xFFD7EAFF) else Color(0xE6F8FCFF))
                    .border(1.dp,if(selected)teal else Color.White,RoundedCornerShape(18.dp))
                    .clickable(enabled=!busy){answers=q.updateAnswer(answers,index,option.value)}.padding(end=12.dp),verticalAlignment=Alignment.CenterVertically) {
                    RadioButton(selected=selected,enabled=!busy,onClick={answers=q.updateAnswer(answers,index,option.value)})
                    Text(option.label,color=ink,fontSize=13.sp,modifier=Modifier.padding(vertical=10.dp))
                }
            }
        }
    }
    Spacer(Modifier.height(18.dp))
    Row(horizontalArrangement=Arrangement.spacedBy(14.dp),verticalAlignment=Alignment.CenterVertically) {
        Box(Modifier.weight(1f)){SoftAction("Anterior",Modifier.fillMaxWidth()){if(position>0 && !busy){index=visible[position-1];onStepChanged()}}}
        Box(Modifier.weight(1f)) {
            if(!last) MainButton("Siguiente",!busy && canAdvance){index=visible[position+1];onStepChanged()}
            else MainButton(if(busy)"Enviando…" else "Finalizar",!busy && q.complete(answers)){onSubmit(answers,startedAt)}
        }
    }
    if(error!=null)Message(error)
    if(q.needsSupport(answers)) {
        Spacer(Modifier.height(12.dp))
        Glass(Modifier.fillMaxWidth()) {
            Column {
                Text("Puedes buscar apoyo ahora",color=ink,fontWeight=FontWeight.Bold)
                Text("No necesitas terminar el cuestionario para acceder a los recursos de ayuda.",color=muted,fontSize=12.sp)
                TextButton(onClick=onResources){Text("Ver recursos de ayuda")}
            }
        }
    } else TextButton(onClick=onResources){Text("Necesito apoyo ahora")}
    Text(if (studyParticipant) "Este cuestionario no da un diagnóstico. El equipo revisa las respuestas, pero no necesariamente de inmediato."
        else "Este cuestionario es un ejercicio de reflexión. Las respuestas se descartan al finalizar.",
        color=muted,fontSize=11.sp,lineHeight=16.sp)
    Text(q.attribution,color=muted,fontSize=10.sp,lineHeight=15.sp,modifier=Modifier.padding(top=12.dp))
}

@Composable
private fun ChatPage(
    controller: GstiController,
    pageScroll: ScrollState,
    studyParticipant: Boolean,
    onResources: () -> Unit,
    onStudyRequest: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val keyboard = LocalSoftwareKeyboardController.current
    var showInfo by remember { mutableStateOf(false) }
    var showClear by remember { mutableStateOf(false) }
    var accepted by remember(studyParticipant) { mutableStateOf(false) }
    var draft by remember { mutableStateOf("") }
    var draftId by remember { mutableStateOf<String?>(null) }
    var messages by remember { mutableStateOf(emptyList<ChatMessage>()) }
    var status by remember { mutableStateOf<ChatStatus?>(null) }
    var generation by remember { mutableStateOf<String?>(null) }
    var nextBefore by remember { mutableStateOf<Long?>(null) }
    var historyBusy by remember { mutableStateOf(false) }
    var scrollRequest by remember { mutableIntStateOf(0) }
    var loadFailed by remember { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    var sending by remember { mutableStateOf(false) }
    var showSupport by remember { mutableStateOf(false) }
    var offerStudyRequest by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val available = status?.let { it.aiAvailable || it.supportAvailable } == true
    val shareStudyAlerts = studyParticipant && status?.supportAvailable == true
    val persistent = status?.historyAvailable == true

    fun showHistory(page: ChatHistoryPage) {
        messages = page.messages
        generation = page.generation
        nextBefore = page.nextBefore
        showSupport = page.lastReply?.supportResources == true
        offerStudyRequest = page.lastReply?.offerStudyRequest == true
        scrollRequest++
    }

    LaunchedEffect(refresh) {
        status = null
        generation = null
        loadFailed = false
        error = null
        try {
            status = controller.chatStatus()
            if (status?.historyAvailable == true) showHistory(controller.chatHistory())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (status == null) loadFailed = true
            else error = "No se pudo abrir el historial del chat. Vuelve a intentarlo."
        }
    }
    LaunchedEffect(scrollRequest) {
        if (messages.isNotEmpty()) pageScroll.animateScrollTo(pageScroll.maxValue)
    }

    if (showInfo) {
        AlertDialog(
            onDismissRequest = { showInfo = false },
            title = { Text("Chat de apoyo de Safe") },
            text = {
                val alertNotice = if (shareStudyAlerts)
                    " Si se detecta una señal de posible suicidio o autolesión, Safe guarda un aviso para el equipo del estudio " +
                        "con tu código de participante, el motivo general y la fecha. La revisión puede demorar." else ""
                val historyNotice = if (persistent)
                    "Safe guarda tu conversación cifrada en tu cuenta. Puedes retomar el chat o borrar tu historial desde aquí."
                else "La conversación se conserva en esta pantalla mientras el chat está abierto."
                Text("Cuando la IA está disponible, Safe puede compartir tu mensaje y parte de la conversación reciente " +
                    "con un servicio externo para responderte. " +
                    "Evita incluir nombres, datos de contacto o información que te identifique. " +
                    historyNotice + alertNotice)
            },
            confirmButton = {
                TextButton(onClick = { if (available) accepted = true; showInfo = false }) {
                    Text(if (accepted || !available) "Entendido" else "Aceptar y continuar")
                }
            },
            dismissButton = { if (!accepted && available) TextButton(onClick = { showInfo = false }) { Text("Cancelar") } }
        )
    }
    if (showClear) {
        AlertDialog(
            onDismissRequest = { showClear = false },
            title = { Text("Borrar el historial del chat") },
            text = { Text("Se eliminará la conversación de tu cuenta en Safe. Esta acción es permanente.") },
            dismissButton = { TextButton(onClick = { showClear = false }) { Text("Cancelar") } },
            confirmButton = {
                TextButton(onClick = {
                    showClear = false
                    historyBusy = true
                    error = null
                    scope.launch {
                        try {
                            showHistory(controller.clearChatHistory())
                            draft = ""
                            draftId = null
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            error = "No se pudo borrar el historial. Vuelve a intentarlo."
                        } finally {
                            historyBusy = false
                        }
                    }
                }) { Text("Borrar historial") }
            },
        )
    }
    Heading("Chat de apoyo", "Apoyo general con IA. En una emergencia, busca ayuda inmediata.")
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        SoftAction("Recursos de ayuda", Modifier.weight(1f), onResources)
        SoftAction("Cómo funciona", Modifier.weight(1f)) { showInfo = true }
    }
    Spacer(Modifier.height(18.dp))
    if (!available) {
        Text(when {
            loadFailed -> "No se pudo comprobar el estado del chat."
            status == null -> "Comprobando si el chat está disponible…"
            else -> "El chat de apoyo todavía no está disponible."
        }, color = muted)
        if (loadFailed || status != null) TextButton(onClick = { refresh++ }) { Text("Volver a comprobar") }
        return
    }
    if (status?.aiAvailable == false) {
        Text("Por ahora, el chat solo puede ofrecer orientación básica si detecta una situación de riesgo.", color = muted)
        Spacer(Modifier.height(12.dp))
    }
    if (persistent && generation == null) {
        Text(error ?: "Cargando tu historial…", color = muted)
        if (error != null) TextButton(onClick = { refresh++ }) { Text("Volver a cargar el historial") }
        return
    }

    val earlier = nextBefore
    if (earlier != null) {
        TextButton(enabled = !historyBusy && !sending, onClick = {
            historyBusy = true
            error = null
            scope.launch {
                try {
                    val older = controller.chatHistory(earlier)
                    if (older.generation == generation) {
                        messages = older.messages + messages
                        nextBefore = older.nextBefore
                    } else {
                        showHistory(controller.chatHistory())
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    error = "No se pudieron cargar los mensajes anteriores."
                } finally {
                    historyBusy = false
                }
            }
        }) { Text("Cargar mensajes anteriores") }
    }
    if (persistent && messages.isNotEmpty()) {
        TextButton(enabled = !historyBusy && !sending, onClick = { showClear = true }) { Text("Borrar historial") }
    }
    if (messages.isEmpty() && accepted) Bubble("Hola. ¿De qué te gustaría hablar hoy?", false)
    messages.forEach { Bubble(it.content, it.user) }
    if (showSupport) TextButton(onClick = onResources) { Text("Abrir recursos de ayuda") }
    if (offerStudyRequest && !studyParticipant) {
        TextButton(onClick = onStudyRequest) { Text("Solicitar participar en el estudio") }
    }
    if (persistent && !accepted) error?.let { Message(it) }
    if (!accepted) {
        Text("Antes de escribir, revisa cómo se guarda y se comparte tu conversación.", color = muted)
        Spacer(Modifier.height(14.dp))
        MainButton(if (messages.isEmpty()) "Empezar conversación" else "Continuar conversación",
            enabled = !historyBusy) { showInfo = true }
        return
    }

    Glass(Modifier.fillMaxWidth()) {
        Column {
            OutlinedTextField(
                value = draft,
                onValueChange = { draft = it.take(CHAT_MESSAGE_LIMIT); draftId = null },
                enabled = !sending && !historyBusy,
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Escribe un mensaje") },
                maxLines = 4
            )
            error?.let { Message(it) }
            Spacer(Modifier.height(12.dp))
            MainButton(if (sending) "Respondiendo…" else "Enviar",
                enabled = !sending && !historyBusy && draft.isNotBlank()) {
                val pending = messages + ChatMessage(draft.trim(), user = true)
                val id = draftId ?: UUID.randomUUID().toString().also { draftId = it }
                keyboard?.hide()
                sending = true
                error = null
                scope.launch {
                    try {
                        val currentGeneration = generation
                        val response = if (persistent && currentGeneration != null)
                            controller.saveChatTurn(pending.last().content, id, currentGeneration, shareStudyAlerts)
                        else controller.sendChat(pending, shareStudyAlerts)
                        messages = pending + ChatMessage(response.reply, user = false)
                        showSupport = response.supportResources
                        offerStudyRequest = response.offerStudyRequest
                        draft = ""
                        draftId = null
                        scrollRequest++
                        if (!response.saved) error = "Esta respuesta se mostró, pero no se pudo guardar en el historial."
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        if (e is ApiException && e.status == 409 && persistent) {
                            generation = null
                            draftId = null
                        }
                        error = if (e is ApiException && e.status in setOf(409, 429, 503)) e.message
                            else "No se pudo enviar el mensaje. Intenta de nuevo o abre Recursos de ayuda."
                    } finally {
                        sending = false
                    }
                }
            }
        }
    }
}

@Composable
private fun Bubble(text:String,user:Boolean) {
    Row(Modifier.fillMaxWidth().padding(bottom=13.dp),horizontalArrangement=if(user)Arrangement.End else Arrangement.Start) {
        Box(Modifier.widthIn(max=285.dp).shadow(6.dp,RoundedCornerShape(22.dp),ambientColor=Color(0x227AADD9),spotColor=Color(0x227AADD9))
            .clip(RoundedCornerShape(22.dp)).background(if(user)Brush.verticalGradient(listOf(Color(0xFF57A8F7),Color(0xFF3088E2))) else Brush.verticalGradient(listOf(Color(0xEFFFFFFF),Color(0xC9EAF5FF))))
            .border(1.dp,Color.White.copy(alpha=.8f),RoundedCornerShape(22.dp)).padding(16.dp)) {
            Text(text,color=if(user)Color.White else ink,fontSize=14.sp,lineHeight=21.sp)
        }
    }
}

@Composable
private fun StudyRequestPage(state: AppState, controller: GstiController) {
    var email by rememberSaveable { mutableStateOf(state.profile.email) }
    Heading("Participar en el estudio", "El equipo de Safe revisará tu solicitud y coordinará el consentimiento contigo.")
    Glass(Modifier.fillMaxWidth()) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            when (state.studyRequestStatus) {
                null -> if (state.busy) {
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                } else {
                    MainButton("Reintentar", true, controller::refreshStudyRequest)
                }
                StudyRequestStatus.NONE -> {
                    OutlinedTextField(email, { email = it.take(254) }, enabled = !state.busy,
                        modifier = Modifier.fillMaxWidth(), label = { Text("Correo de contacto") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email))
                    Text("El equipo usará este correo para contactarte.", color = muted, fontSize = 13.sp)
                    MainButton(if (state.busy) "Enviando…" else "Enviar solicitud",
                        !state.busy && email.isNotBlank()) { controller.submitStudyRequest(email) }
                }
                StudyRequestStatus.PENDING -> {
                    Text("Pendiente de revisión", color = ink, fontWeight = FontWeight.Bold)
                    Text("Puedes consultar aquí el estado de tu solicitud.", color = muted, fontSize = 13.sp)
                    MainButton("Actualizar estado", !state.busy, controller::refreshStudyRequest)
                }
                StudyRequestStatus.APPROVED -> {
                    Text("Solicitud aprobada", color = ink, fontWeight = FontWeight.Bold)
                    Text("Vuelve a entrar con esta misma cuenta para acceder a las funciones del estudio.",
                        color = muted, fontSize = 13.sp)
                    MainButton("Cerrar sesión", !state.busy, controller::signOut)
                }
                StudyRequestStatus.DECLINED -> {
                    Text("Solicitud no aprobada", color = ink, fontWeight = FontWeight.Bold)
                    Text("Si tienes preguntas, contacta al equipo del estudio.", color = muted, fontSize = 13.sp)
                }
                StudyRequestStatus.WITHDRAWN -> {
                    Text("Participación finalizada", color = ink, fontWeight = FontWeight.Bold)
                    Text("Si tienes preguntas, contacta al equipo del estudio.", color = muted, fontSize = 13.sp)
                }
            }
        }
    }
    if (state.error != null) Message(state.error)
}

@Composable
private fun HealthPage(state: AppState, controller: GstiController) {
    val launcher = rememberLauncherForActivityResult(PermissionController.createRequestPermissionResultContract()) { granted ->
        if (granted.containsAll(HealthConnectCollector.permissions)) controller.syncHealth()
        else controller.healthPermissionDenied()
    }
    val automaticAccess = rememberLauncherForActivityResult(PermissionController.createRequestPermissionResultContract()) {
        controller.setAutomaticHealthEnabled(true)
    }
    Heading("Conecta tus\ndatos de salud","Sincroniza tu información desde Health Connect cuando tú lo decidas.")
    ProfileAction("Smartwatch", "Configura tu reloj y comprueba sus datos", "link", controller::showSmartwatch)
    Glass(Modifier.fillMaxWidth()) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            IconTile("link",60);Spacer(Modifier.width(16.dp))
            Column {Text("Health Connect",color=ink,fontSize=20.sp,fontWeight=FontWeight.Bold);Text("Tu actividad, en un solo lugar.",color=muted,fontSize=12.sp,modifier=Modifier.padding(top=6.dp))}
        }
    }
    Spacer(Modifier.height(18.dp))
    Glass(Modifier.fillMaxWidth()) {
        Column {
            HealthRow("steps","Pasos","Pasos registrados durante el último día.")
            HorizontalDivider(color=Color.White,modifier=Modifier.padding(vertical=14.dp))
            HealthRow("heart","Pulso","Frecuencia cardíaca disponible.")
            HorizontalDivider(color=Color.White,modifier=Modifier.padding(vertical=14.dp))
            HealthRow("moon","Duración del sueño","Duración de la última noche completa.")
        }
    }
    Spacer(Modifier.height(22.dp))
    MainButton(if (state.busy) "Sincronizando…" else "Autorizar y sincronizar",
        !state.busy && (state.hasPendingSensorBatch || state.healthAvailable)) {
        if (state.hasPendingSensorBatch) controller.syncHealth()
        else launcher.launch(HealthConnectCollector.permissions)
    }
    if (!state.healthAvailable) Message("Health Connect no está disponible en este dispositivo.")
    if (state.hasPendingSensorBatch) Message("Hay un lote pendiente de envío.")
    if (state.error != null) Message(state.error)
    if (state.notice != null) Message(state.notice, true)
    Spacer(Modifier.height(18.dp))
    if (state.automaticHealthAvailable) {
        StudyToggle("Sincronización automática", "Con tu permiso, Safe envía pasos, sueño y pulso al estudio en segundo plano.",
            state.automaticHealthEnabled, !state.busy) { enabled ->
            if (enabled) automaticAccess.launch(HealthConnectCollector.backgroundPermissions)
            else controller.setAutomaticHealthEnabled(false)
        }
    } else if (state.healthAvailable) {
        Text("Este dispositivo permite la sincronización manual.", color = muted, fontSize = 12.sp)
    }
}

@Composable
private fun SmartwatchPage(state: AppState, controller: GstiController) {
    Heading("Smartwatch", "Elige si usas un reloj inteligente con este teléfono.")
    Glass(Modifier.fillMaxWidth()) {
        Column {
            Text("¿Tienes un smartwatch?", color = ink, fontWeight = FontWeight.Bold, fontSize = 17.sp)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FilterChip(selected = state.hasSmartwatch == true, onClick = { controller.setSmartwatchChoice(true) },
                    label = { Text("Sí, tengo") })
                FilterChip(selected = state.hasSmartwatch == false, onClick = { controller.setSmartwatchChoice(false) },
                    label = { Text("No tengo") })
            }
        }
    }
    Spacer(Modifier.height(14.dp))
    when (state.hasSmartwatch) {
        true -> WearableSetup(state, controller)
        false -> Text("Puedes usar Safe sin un reloj.", color = muted, fontSize = 13.sp)
        null -> Unit
    }
    Spacer(Modifier.height(16.dp))
    SoftAction("Volver", Modifier.fillMaxWidth(), controller::closeSmartwatch)
}

@Composable
private fun WearableSetup(state: AppState, controller: GstiController) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var checkMessage by remember { mutableStateOf<String?>(null) }
    var checking by remember { mutableStateOf(false) }
    val permissions = rememberLauncherForActivityResult(PermissionController.createRequestPermissionResultContract()) {
        scope.launch {
            try {
                val sources = listOf(
                    "Gadgetbridge" to HealthConnectCollector.GADGETBRIDGE_PACKAGE,
                    "FitPro" to HealthConnectCollector.FITPRO_PACKAGE
                ).mapNotNull { (name, packageName) ->
                    name.takeIf { controller.checkWearable(packageName) }
                }
                checkMessage = if (sources.isEmpty()) {
                    "No encontramos pasos del reloj en Health Connect en los últimos 7 días. " +
                        "Comprueba que el reloj esté sincronizado y que su app pueda compartir pasos."
                } else {
                    "Health Connect recibió pasos de ${sources.joinToString(" y ")}. " +
                        "Puedes enviarlos o activar el envío automático desde Datos de salud."
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: IllegalStateException) {
                checkMessage = e.message ?: "No se pudieron comprobar los pasos del reloj."
            } catch (_: Exception) {
                checkMessage = "Revisa que Safe tenga permiso para leer pasos en Health Connect."
            } finally {
                checking = false
            }
        }
    }
    Glass(Modifier.fillMaxWidth()) {
        Column {
            Text("Conexión del reloj", color = ink, fontWeight = FontWeight.Bold, fontSize = 17.sp)
            Text("Vincula el reloj en su app. Con Gadgetbridge puedes compartir pasos en Health Connect al sincronizar.",
                color = muted, fontSize = 13.sp, lineHeight = 19.sp, modifier = Modifier.padding(top = 6.dp, bottom = 12.dp))
            MainButton("Abrir FitPro") {
                val launch = context.packageManager.getLaunchIntentForPackage(HealthConnectCollector.FITPRO_PACKAGE)
                val store = Intent(Intent.ACTION_VIEW,
                    Uri.parse("https://play.google.com/store/apps/details?id=${HealthConnectCollector.FITPRO_PACKAGE}"))
                if (!(launch != null && openExternalActivity(context, launch)) && !openExternalActivity(context, store)) {
                    checkMessage = "Busca FitPro en Google Play y vuelve a Safe cuando el reloj esté vinculado."
                }
            }
            TextButton(onClick = {
                val launch = context.packageManager.getLaunchIntentForPackage(HealthConnectCollector.GADGETBRIDGE_PACKAGE)
                val download = Intent(Intent.ACTION_VIEW,
                    Uri.parse("https://f-droid.org/packages/${HealthConnectCollector.GADGETBRIDGE_PACKAGE}/"))
                if (!(launch != null && openExternalActivity(context, launch)) && !openExternalActivity(context, download)) {
                    checkMessage = "Busca Gadgetbridge en F-Droid y vuelve a Safe después de vincular el reloj."
                }
            }) { Text("Abrir Gadgetbridge") }
            if (state.studyParticipant) {
                TextButton(onClick = {
                    if (!openExternalActivity(context, Intent(HealthConnectClient.ACTION_HEALTH_CONNECT_SETTINGS))) {
                        checkMessage = "Busca Health Connect en los ajustes de tu teléfono."
                    }
                }) { Text("Abrir Health Connect") }
                OutlinedButton(
                    onClick = {
                        checking = true
                        checkMessage = null
                        permissions.launch(setOf(HealthConnectCollector.stepsPermission))
                    },
                    enabled = !checking && state.healthAvailable,
                    modifier = Modifier.fillMaxWidth(),
                ) { Text(if (checking) "Comprobando…" else "Comprobar pasos del reloj") }
                if (!state.healthAvailable) {
                    Text("Configura Health Connect en tu teléfono para comprobar los pasos.",
                        color = muted, fontSize = 13.sp, modifier = Modifier.padding(top = 8.dp))
                }
            } else {
                Text("La sincronización en Safe se habilita al participar en el estudio.",
                    color = muted, fontSize = 13.sp, modifier = Modifier.padding(top = 12.dp))
            }
            checkMessage?.let {
                Text(it, color = ink, fontSize = 13.sp, lineHeight = 19.sp,
                    modifier = Modifier.padding(top = 12.dp).semantics { liveRegion = LiveRegionMode.Polite })
            }
        }
    }
}

private fun openExternalActivity(context: Context, intent: Intent): Boolean = try {
    context.startActivity(intent)
    true
} catch (_: ActivityNotFoundException) {
    false
} catch (_: SecurityException) {
    false
}

@Composable
private fun HealthRow(icon:String,title:String,description:String) {
    Row(verticalAlignment=Alignment.CenterVertically) {
        IconTile(icon,46);Spacer(Modifier.width(14.dp))
        Column {Text(title,color=ink,fontSize=16.sp,fontWeight=FontWeight.SemiBold);Text(description,color=muted,fontSize=12.sp,lineHeight=18.sp,modifier=Modifier.padding(top=4.dp))}
    }
}

@Composable
private fun ResourcesPage(back:()->Unit) {
    Heading("Aquí puedes\nencontrar apoyo","Información y recursos para cuando lo necesites.")
    ResourceCard("chat","Contactar apoyo","Habla con una persona de confianza que pueda escucharte y acompañarte.","Orientación · Acompañamiento")
    ResourceCard("help","Ayuda urgente","Si hay peligro inmediato, acude al servicio de emergencias más cercano o pide a alguien de confianza que te acompañe.","Atención inmediata")
    ResourceCard("book","Más recursos","Consulta con el equipo del estudio los servicios de apoyo y las guías disponibles en tu institución.","Información · Servicios de apoyo")
    Glass(Modifier.fillMaxWidth()) {
        Column {Text("Tu bienestar también importa.",color=ink,fontSize=18.sp,fontWeight=FontWeight.Bold)
            Text("Es válido pedir ayuda.",color=muted,fontSize=14.sp,modifier=Modifier.padding(top=6.dp))}
    }
    Spacer(Modifier.height(18.dp));SoftAction("Volver al inicio",Modifier.fillMaxWidth(),back)
}

@Composable
private fun ResourceCard(icon:String,title:String,description:String,tag:String) {
    Glass(Modifier.fillMaxWidth()) {
        Column {
            Row(verticalAlignment=Alignment.Top) {
                IconTile(icon,48);Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(title,color=ink,fontSize=18.sp,fontWeight=FontWeight.Bold)
                    Text(description,color=muted,fontSize=13.sp,lineHeight=20.sp,modifier=Modifier.padding(top=7.dp))
                }
            }
            Text(tag,color=indigo,fontSize=11.sp,modifier=Modifier.padding(top=15.dp).clip(CircleShape).background(Color.White.copy(alpha=.6f)).padding(horizontal=12.dp,vertical=7.dp))
        }
    }
    Spacer(Modifier.height(15.dp))
}

@Composable
private fun CheckInPage(prompt: EmaPrompt?, busy: Boolean, error: String?, studyParticipant: Boolean,
    onSubmit: (List<Int>, String) -> Unit, onResources: () -> Unit) {
    var mood by rememberSaveable(prompt?.id) { mutableIntStateOf(5) }
    var stress by rememberSaveable(prompt?.id) { mutableIntStateOf(5) }
    var loneliness by rememberSaveable(prompt?.id) { mutableIntStateOf(5) }
    var sleep by rememberSaveable(prompt?.id) { mutableIntStateOf(5) }
    val startedAt = remember(prompt?.id) { timestampNow() }
    Text("Check-in diario", color = ink, fontSize = 30.sp, fontWeight = FontWeight.Bold)
    Text("Responde según cómo te sientes ahora. No hay respuestas correctas.",
        color = muted, fontSize = 14.sp, lineHeight = 20.sp)
    if (!studyParticipant) Text("Las respuestas se descartan al finalizar.", color = muted, fontSize = 12.sp)
    Spacer(Modifier.height(23.dp))
    Glass(Modifier.fillMaxWidth()) {
        Column {
            Text("TU BIENESTAR HOY", color = indigo, fontSize = 12.sp,
                fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(18.dp))
            Scale("¿Cómo está tu ánimo?", "Muy bajo", "Muy bien", mood) { mood = it }
            Scale("¿Cuánto estrés sientes?", "Nada", "Mucho", stress) { stress = it }
            Scale("¿Qué tanta soledad sientes?", "Nada", "Mucha", loneliness) { loneliness = it }
            Scale("¿Cómo fue tu descanso?", "Muy malo", "Muy bueno", sleep) { sleep = it }
            Text("Cada escala va de 0 a 10.", color = muted, fontSize = 12.sp)
            if (error != null) Message(error)
            Spacer(Modifier.height(16.dp))
            MainButton(when {
                busy -> "Enviando…"
                studyParticipant -> "Enviar respuestas"
                else -> "Finalizar"
            }, !busy) {
                onSubmit(listOf(mood, stress, loneliness, sleep), startedAt)
            }
        }
    }
    Spacer(Modifier.height(15.dp))
    TextButton(onClick = onResources) { Text("Necesito apoyo ahora", color = indigo) }
}

@Composable
private fun Scale(title: String, low: String, high: String, value: Int, change: (Int) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(title, color = ink, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        Text("$value", color = indigo, fontSize = 19.sp, fontWeight = FontWeight.Bold)
    }
    Slider(value.toFloat(), { change(it.toInt()) }, valueRange = 0f..10f, steps = 9,
        colors = SliderDefaults.colors(thumbColor = indigo, activeTrackColor = teal))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(low, color = muted, fontSize = 11.sp)
        Text(high, color = muted, fontSize = 11.sp)
    }
    Spacer(Modifier.height(23.dp))
}

@Composable
private fun AccountPage(creating: Boolean, busy: Boolean, error: String?, onSubmit: (String, String) -> Unit,
    onGoogle: (() -> Unit)?, onChangeMode: () -> Unit) {
    var email by rememberSaveable { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var confirmation by remember { mutableStateOf("") }
    var passwordVisible by rememberSaveable { mutableStateOf(false) }
    val keyboard = LocalSoftwareKeyboardController.current
    val mismatch = creating && confirmation.isNotEmpty() && confirmation != password
    val passwordValid = if (creating) password.length >= 12 && confirmation == password else password.isNotEmpty()
    val canSubmit = !busy && email.isNotBlank() && passwordValid
    val submit = { if (canSubmit) { keyboard?.hide(); onSubmit(email, password) } }
    Spacer(Modifier.height(26.dp))
    Heading("Bienvenido a Safe", "Un espacio para conectar contigo y cuidar tu bienestar.")
    Glass(Modifier.fillMaxWidth()) {
        Column {
            Text(if (creating) "Crea tu cuenta" else "Iniciar sesión", color = ink, fontSize = 21.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(18.dp))
            OutlinedTextField(email, { email = it.take(254) }, enabled = !busy,
                modifier = Modifier.fillMaxWidth(), label = { Text("Correo electrónico") },
                leadingIcon = { SafeIcon("profile") }, singleLine = true, shape = RoundedCornerShape(18.dp),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next))
            Spacer(Modifier.height(14.dp))
            OutlinedTextField(password, { password = it.take(128) }, enabled = !busy,
                modifier = Modifier.fillMaxWidth(), label = { Text("Contraseña") }, singleLine = true,
                shape = RoundedCornerShape(18.dp),
                visualTransformation = if (passwordVisible) VisualTransformation.None else PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password,
                    imeAction = if (creating) ImeAction.Next else ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { submit() }), trailingIcon = {
                    TextButton(onClick = { passwordVisible = !passwordVisible }, enabled = !busy) {
                        Text(if (passwordVisible) "Ocultar" else "Mostrar", fontSize = 11.sp)
                    }
                }, supportingText = if (creating) { { Text("Usa al menos 12 caracteres.") } } else null)
            if (creating) {
                Spacer(Modifier.height(6.dp))
                OutlinedTextField(confirmation, { confirmation = it.take(128) }, enabled = !busy,
                    modifier = Modifier.fillMaxWidth(), label = { Text("Confirma tu contraseña") }, singleLine = true,
                    shape = RoundedCornerShape(18.dp), isError = mismatch,
                    visualTransformation = if (passwordVisible) VisualTransformation.None else PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { submit() }),
                    supportingText = if (mismatch) { { Text("Las contraseñas deben coincidir.") } } else null)
            }
            if (error != null) Message(error)
            Spacer(Modifier.height(22.dp))
            MainButton(when {
                busy -> "Un momento…"
                creating -> "Crear cuenta"
                else -> "Iniciar sesión"
            }, canSubmit, submit)
            Row(Modifier.fillMaxWidth().padding(vertical = 13.dp), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                HorizontalDivider(Modifier.weight(1f), color = Color(0xFFD6E3F0))
                Text("o", color = muted, fontSize = 12.sp)
                HorizontalDivider(Modifier.weight(1f), color = Color(0xFFD6E3F0))
            }
            OutlinedButton(onClick = { keyboard?.hide(); onGoogle?.invoke() }, enabled = !busy && onGoogle != null,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp), shape = CircleShape,
                border = BorderStroke(1.dp, Color(0xFF747775)),
                colors = ButtonDefaults.outlinedButtonColors(containerColor = Color.White, contentColor = Color(0xFF1F1F1F))) {
                Image(painterResource(R.drawable.google_sign_in_mark), contentDescription = null,
                    modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(10.dp))
                Text("Acceder con Google", fontSize = 14.sp, fontWeight = FontWeight.Medium)
            }
        }
    }
    TextButton(onClick = { keyboard?.hide(); onChangeMode() }, enabled = !busy,
        modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
        Text(if (creating) "Volver a iniciar sesión" else "Crear cuenta")
    }
}

@Composable
private fun ProfileAvatar(profile: LocalProfile, size: Int, onClick: () -> Unit) {
    val photo by produceState<ImageBitmap?>(initialValue = null, profile.photoPath) {
        value = withContext(Dispatchers.IO) {
            profile.photoPath?.let { runCatching { BitmapFactory.decodeFile(it)?.asImageBitmap() }.getOrNull() }
        }
    }
    Box(Modifier.size(size.dp).shadow(9.dp, CircleShape, ambientColor = Color(0x337BA9D3), spotColor = Color(0x337BA9D3))
        .clip(CircleShape).background(Brush.linearGradient(listOf(Color.White, Color(0xFFCEE6FF))))
        .border(2.dp, Color.White, CircleShape).clickable(onClick = onClick)
        .semantics { contentDescription = "Foto de perfil" }, contentAlignment = Alignment.Center) {
        if (photo != null) Image(photo!!, contentDescription = null, contentScale = ContentScale.Crop,
            modifier = Modifier.fillMaxSize())
        else Text(profile.name.take(1).ifBlank { "S" }.uppercase(), color = indigo, fontWeight = FontWeight.Bold, fontSize = (size * .4f).sp)
    }
}

@Composable
private fun ProfileScreen(state: AppState, controller: GstiController) {
    var editing by rememberSaveable { mutableStateOf(false) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) controller.setProfilePhoto(uri)
    }
    if (editing) {
        var name by rememberSaveable { mutableStateOf(state.profile.name) }
        var email by rememberSaveable { mutableStateOf(state.profile.email) }
        var bio by rememberSaveable { mutableStateOf(state.profile.bio) }
        AlertDialog(onDismissRequest = { editing = false },
            title = { Text("Editar perfil", color = ink) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    OutlinedTextField(name, { name = it.take(64) }, label = { Text("Nombre") }, singleLine = true)
                    OutlinedTextField(email, { email = it.take(120) }, label = { Text("Correo (opcional)") },
                        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email))
                    OutlinedTextField(bio, { bio = it.take(180) }, label = { Text("Sobre mí (opcional)") }, minLines = 2)
                    Text("Estos datos se guardan en este teléfono.", color = muted, fontSize = 12.sp)
                }
            },
            confirmButton = {
                TextButton(onClick = { controller.saveProfile(name, email, bio); editing = false },
                    enabled = name.isNotBlank() && !state.busy) { Text("Guardar") }
            }, dismissButton = { TextButton(onClick = { editing = false }) { Text("Cancelar") } })
    }
    Heading("Mi perfil", "Tu espacio en Safe.")
    Glass(Modifier.fillMaxWidth()) {
        Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            ProfileAvatar(state.profile, 96) { if (!state.busy) picker.launch("image/*") }
            TextButton(onClick = { picker.launch("image/*") }, enabled = !state.busy) {
                Text(if (state.profile.photoPath == null) "Añadir foto" else "Cambiar foto", fontSize = 12.sp)
            }
            if (state.profile.name.isNotBlank()) Text(state.profile.name, color = ink, fontSize = 23.sp,
                fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
            Text(if (state.studyParticipant) "Participante ${state.participantCode}" else "Cuenta personal",
                color = muted, fontSize = 12.sp,
                modifier = Modifier.padding(top = 5.dp))
            if (state.profile.email.isNotBlank()) Text(state.profile.email, color = muted, fontSize = 13.sp,
                modifier = Modifier.padding(top = 9.dp), textAlign = TextAlign.Center)
            if (state.profile.bio.isNotBlank()) Text(state.profile.bio, color = muted, fontSize = 13.sp,
                lineHeight = 19.sp, modifier = Modifier.padding(top = 10.dp), textAlign = TextAlign.Center)
            Spacer(Modifier.height(18.dp))
            SoftAction("Editar perfil", Modifier.fillMaxWidth()) { editing = true }
            if (state.profile.photoPath != null) TextButton(onClick = controller::removeProfilePhoto, enabled = !state.busy) {
                Text("Quitar foto", fontSize = 12.sp)
            }
        }
    }
    if (state.busy) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 14.dp))
    if (state.error != null) Message(state.error)
    if (state.notice != null) Message(state.notice, true)
    Spacer(Modifier.height(14.dp))
    if (state.studyParticipant) {
        ReminderSettings(state, controller)
        Spacer(Modifier.height(10.dp))
        ProfileAction("Datos de salud", "Permisos y sincronización", "heart", controller::showHealth)
    } else {
        ProfileAction("Solicitar participar", "Envía o consulta tu solicitud", "form", controller::showStudyRequest)
    }
    ProfileAction("Smartwatch", "Indica si usas un reloj inteligente", "link", controller::showSmartwatch)
    ProfileAction("Recursos de ayuda", "Información y opciones de apoyo", "help", controller::showResources)
    Text("Tu foto y los datos de este perfil se guardan únicamente en este teléfono.",
        color = muted, fontSize = 11.sp, lineHeight = 17.sp, modifier = Modifier.padding(vertical = 10.dp))
    SoftAction("Cerrar sesión", Modifier.fillMaxWidth(), controller::signOut)
}

@Composable
private fun ReminderSettings(state: AppState, controller: GstiController) {
    val context = LocalContext.current
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        controller.setRemindersEnabled(true)
    }
    StudyToggle("Recordatorios de check-in", "Recibe un aviso cuando tengas un check-in disponible.",
        state.remindersEnabled, !state.busy) { enabled ->
        if (enabled && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            permission.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else controller.setRemindersEnabled(enabled)
    }
    if (!state.notificationsAllowed) TextButton(onClick = {
        context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
    }) { Text("Ajustes de notificaciones") }
}

@Composable
private fun StudyToggle(title: String, description: String, checked: Boolean, enabled: Boolean,
    onCheckedChange: (Boolean) -> Unit) {
    Glass(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f).padding(end = 12.dp)) {
                Text(title, color = ink, fontWeight = FontWeight.Bold, fontSize = 15.sp)
                Text(description, color = muted, fontSize = 12.sp, lineHeight = 18.sp,
                    modifier = Modifier.padding(top = 4.dp))
            }
            Switch(checked, onCheckedChange, Modifier.semantics { contentDescription = title }, enabled = enabled)
        }
    }
}

@Composable
private fun ProfileAction(title: String, subtitle: String, icon: String, action: () -> Unit) {
    Glass(Modifier.fillMaxWidth().clickable(onClick = action)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            SafeIcon(icon, modifier = Modifier.size(22.dp)); Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(title, color = ink, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Text(subtitle, color = muted, fontSize = 11.sp, modifier = Modifier.padding(top = 4.dp))
            }
            SafeIcon("arrow", modifier = Modifier.size(18.dp))
        }
    }
    Spacer(Modifier.height(10.dp))
}
