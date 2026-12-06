package org.joinmastodon.android.fragments;

import static androidx.test.espresso.Espresso.onView;
import static androidx.test.espresso.action.ViewActions.click;
import static androidx.test.espresso.matcher.RootMatchers.isPlatformPopup;
import static androidx.test.espresso.matcher.ViewMatchers.withId;
import static androidx.test.espresso.matcher.ViewMatchers.withText;
import static org.junit.Assert.*;
import static org.junit.Assume.assumeTrue;

import android.app.Activity;
import android.app.Fragment;
import android.app.Instrumentation;
import android.content.ClipData;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.provider.MediaStore;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.TextView;

import org.joinmastodon.android.ExternalShareActivity;
import org.joinmastodon.android.R;
import org.joinmastodon.android.api.MastodonAPIController;
import org.joinmastodon.android.api.session.AccountSessionManager;
import org.joinmastodon.android.model.Account;
import org.joinmastodon.android.model.Instance;
import org.joinmastodon.android.model.Token;
import org.joinmastodon.android.ui.utils.UiUtils;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Supplier;

import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.filters.SdkSuppress;
import androidx.test.platform.app.InstrumentationRegistry;

/**
 * Attaching media in the composer against an instance whose media configuration comes from a mock instance
 * document, with files served by the app's own content provider. Covers sharing to the app, the system file
 * picker, the photo picker, keyboard insertion and the shared add path that paste, drag and drop and the camera
 * use. Uploads go to a domain that cannot resolve, so nothing leaves the device and each accepted file ends in
 * the normal upload error state.
 */
@RunWith(AndroidJUnit4.class)
@SdkSuppress(minSdkVersion=26) // Instrumentation.ActivityMonitor#onStartActivity and FragmentManager#getFragments
public class ComposeMediaMimeTypesTest{
	/** RFC 6761: never resolves. */
	private static final String DOMAIN="example.invalid";
	private static final String ACCOUNT_ID=DOMAIN+"_123456";
	/** What Pleroma 2.10 serves in configuration.media_attachments.supported_mime_types, v1 and v2. */
	private static final String GENERIC="[\"application/octet-stream\"]";
	private static final String PNG_AND_MP4="[\"image/png\", \"video/mp4\"]";
	private static final String[] DEFAULT_PICKER_TYPES={"image/*", "video/*"};
	private static final String[] DEFAULT_KEYBOARD_TYPES={"image/jpeg", "image/gif", "image/png", "video/mp4"};
	private static final long TIMEOUT_MS=30_000;

	private final Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
	private final Context context=instrumentation.getTargetContext();
	private final List<File> files=new ArrayList<>();
	private ActivityScenario<ExternalShareActivity> scenario;
	private Instrumentation.ActivityMonitor pickerMonitor;
	private Uri jpeg, png, unknown;

	@Before
	public void setUp() throws IOException{
		// Left behind if an earlier run was killed mid-test.
		removeTestAccount();
		assertTrue("the test needs a device without logged-in accounts", AccountSessionManager.getInstance().getLoggedInAccounts().isEmpty());
		jpeg=createFile("photo.jpg", Bitmap.CompressFormat.JPEG);
		png=createFile("image.png", Bitmap.CompressFormat.PNG);
		unknown=createFile("data.bin", null);
		ContentResolver resolver=context.getContentResolver();
		assertEquals("image/jpeg", resolver.getType(jpeg));
		assertEquals("image/png", resolver.getType(png));
		assertEquals("application/octet-stream", resolver.getType(unknown));
	}

	@After
	public void tearDown(){
		if(pickerMonitor!=null)
			instrumentation.removeMonitor(pickerMonitor);
		if(scenario!=null)
			scenario.close();
		removeTestAccount();
		for(File f:files)
			f.delete();
	}

	// Sharing to the app

	@Test
	public void genericDeclarationAcceptsSharedJpeg(){
		ComposeFragment compose=share(GENERIC, jpeg, "image/jpeg");
		assertEquals(1, attachmentCount(compose));
		awaitUploadFailed(compose, 0);
	}

	@Test
	public void genericDeclarationAcceptsSharedPng(){
		ComposeFragment compose=share(GENERIC, png, "image/png");
		assertEquals(1, attachmentCount(compose));
		awaitUploadFailed(compose, 0);
	}

	@Test
	public void explicitListRejectsSharedMismatch(){
		ComposeFragment compose=share(PNG_AND_MP4, jpeg, "image/jpeg");
		assertEquals(0, attachmentCount(compose));
	}

	@Test
	public void explicitListAcceptsSharedMatch(){
		ComposeFragment compose=share(PNG_AND_MP4, png, "image/png");
		assertEquals(1, attachmentCount(compose));
	}

	@Test
	public void missingListAcceptsSharedJpeg(){
		assertEquals(1, attachmentCount(share("null", jpeg, "image/jpeg")));
	}

	@Test
	public void emptyListAcceptsSharedJpeg(){
		assertEquals(1, attachmentCount(share("[]", jpeg, "image/jpeg")));
	}

	@Test
	public void unknownTypeFollowsDeclaration(){
		// The provider reports application/octet-stream for an unknown extension. The generic declaration took
		// such a file before and still does; an explicit list without it still refuses it.
		assertEquals(1, attachmentCount(share(GENERIC, unknown, "application/octet-stream")));
		closeScenario();
		assertEquals(0, attachmentCount(share(PNG_AND_MP4, unknown, "application/octet-stream")));
	}

	// The system file picker and the photo picker

	@Test
	public void genericDeclarationFilePickerOffersMediaAndAttachesJpeg(){
		ComposeFragment compose=share(GENERIC, null, null);
		Intent picker=pick(compose, R.string.sk_attach_file, Intent.ACTION_GET_CONTENT, resultWith(jpeg));
		assertArrayEquals(DEFAULT_PICKER_TYPES, picker.getStringArrayExtra(Intent.EXTRA_MIME_TYPES));
		awaitAttachmentCount(compose, 1);
		awaitUploadFailed(compose, 0);
	}

	@Test
	public void genericDeclarationPhotoPickerAttachesJpegAndPng(){
		assumeTrue("the attach menu offers the photo picker only where the system has one", UiUtils.isPhotoPickerAvailable());
		ComposeFragment compose=share(GENERIC, null, null);
		Intent result=new Intent();
		ClipData clip=ClipData.newRawUri(null, jpeg);
		clip.addItem(new ClipData.Item(png));
		result.setClipData(clip);
		Intent picker=pick(compose, R.string.add_media, MediaStore.ACTION_PICK_IMAGES, result);
		assertNull(picker.getStringArrayExtra(Intent.EXTRA_MIME_TYPES));
		awaitAttachmentCount(compose, 2);
	}

	@Test
	public void explicitListFilePickerOffersListAndRejectsMismatch(){
		ComposeFragment compose=share(PNG_AND_MP4, null, null);
		Intent picker=pick(compose, R.string.sk_attach_file, Intent.ACTION_GET_CONTENT, resultWith(jpeg));
		assertArrayEquals(new String[]{"image/png", "video/mp4"}, picker.getStringArrayExtra(Intent.EXTRA_MIME_TYPES));
		assertEquals(0, attachmentCount(compose));
	}

	@Test
	public void emptyListFilePickerOffersMedia(){
		ComposeFragment compose=share("[]", null, null);
		Intent picker=pick(compose, R.string.sk_attach_file, Intent.ACTION_GET_CONTENT, resultWith(png));
		assertArrayEquals(DEFAULT_PICKER_TYPES, picker.getStringArrayExtra(Intent.EXTRA_MIME_TYPES));
		awaitAttachmentCount(compose, 1);
	}

	// Keyboards, paste, drag and drop and the camera

	@Test
	public void genericDeclarationKeyboardAcceptsImages(){
		ComposeFragment compose=share(GENERIC, null, null);
		assertArrayEquals(DEFAULT_KEYBOARD_TYPES, keyboardMimeTypes(compose));
		assertTrue(onMain(()->compose.onAddMediaAttachmentFromEditText(jpeg, null)));
		assertTrue(onMain(()->compose.onAddMediaAttachmentFromEditText(png, null)));
		assertEquals(2, attachmentCount(compose));
	}

	@Test
	public void explicitListKeyboardOffersListAndRejectsMismatch(){
		ComposeFragment compose=share(PNG_AND_MP4, null, null);
		assertArrayEquals(new String[]{"image/png", "video/mp4"}, keyboardMimeTypes(compose));
		assertFalse(onMain(()->compose.onAddMediaAttachmentFromEditText(jpeg, null)));
		assertEquals(0, attachmentCount(compose));
	}

	@Test
	public void missingListKeyboardAcceptsImages(){
		ComposeFragment compose=share("null", null, null);
		assertArrayEquals(DEFAULT_KEYBOARD_TYPES, keyboardMimeTypes(compose));
	}

	// Helpers

	/**
	 * Logs in to a mock instance that declares {@code supportedMimeTypes} (a JSON value) and opens the composer as
	 * the system share sheet does, optionally sharing one file.
	 */
	private ComposeFragment share(String supportedMimeTypes, Uri stream, String type){
		createSession(supportedMimeTypes);
		Intent intent=new Intent(context, ExternalShareActivity.class).setAction(Intent.ACTION_SEND);
		if(stream!=null){
			intent.setType(type).putExtra(Intent.EXTRA_STREAM, stream);
		}else{
			intent.setType("text/plain").putExtra(Intent.EXTRA_TEXT, "Hello");
		}
		scenario=ActivityScenario.launch(intent);
		return awaitComposeFragment();
	}

	private void createSession(String supportedMimeTypes){
		String json="{"
				+"\"uri\": \""+DOMAIN+"\", \"title\": \"Example\", \"version\": \"2.7.2 (compatible; Pleroma 2.10.2)\","
				+"\"configuration\": {"
				+"\"statuses\": {\"max_characters\": 5000, \"max_media_attachments\": 4},"
				+"\"media_attachments\": {\"image_size_limit\": 16000000, \"video_size_limit\": 16000000,"
				+"\"supported_mime_types\": "+supportedMimeTypes+"}"
				+"}}";
		Instance instance=MastodonAPIController.gson.fromJson(json, Instance.class);
		try{
			instance.postprocess();
		}catch(Exception x){
			throw new AssertionError(x);
		}
		Account self=new Account();
		self.id="123456";
		self.username="user";
		self.acct="user";
		self.displayName="User";
		self.emojis=Collections.emptyList();
		Token token=new Token();
		token.accessToken="test-token";
		token.tokenType="Bearer";
		instrumentation.runOnMainSync(()->AccountSessionManager.getInstance().addAccount(instance, token, self, null, null));
	}

	private ComposeFragment awaitComposeFragment(){
		return await("the composer", ()->{
			AtomicReference<ComposeFragment> found=new AtomicReference<>();
			scenario.onActivity(activity->{
				for(Fragment f:activity.getFragmentManager().getFragments()){
					if(f instanceof ComposeFragment c && c.getView()!=null)
						found.set(c);
				}
			});
			return found.get();
		});
	}

	/** Opens a picker from the attach menu, answers it with {@code result} and returns the intent it got. */
	private Intent pick(ComposeFragment compose, int menuItem, String action, Intent result){
		AtomicReference<Intent> started=new AtomicReference<>();
		pickerMonitor=new Instrumentation.ActivityMonitor(){
			@Override
			public Instrumentation.ActivityResult onStartActivity(Intent intent){
				if(!action.equals(intent.getAction()))
					return null;
				started.set(intent);
				return new Instrumentation.ActivityResult(Activity.RESULT_OK, result);
			}
		};
		instrumentation.addMonitor(pickerMonitor);
		onView(withId(R.id.btn_media)).perform(click());
		onView(withText(menuItem)).inRoot(isPlatformPopup()).perform(click());
		// An intercepted start queues the result on the main thread before the click returns, so once the main thread
		// is idle the composer has accepted or refused the file.
		instrumentation.waitForIdleSync();
		assertNotNull("the picker was not opened", started.get());
		return started.get();
	}

	private static Intent resultWith(Uri uri){
		return new Intent().setData(uri);
	}

	private String[] keyboardMimeTypes(ComposeFragment compose){
		return onMain(()->{
			EditorInfo info=new EditorInfo();
			compose.getView().findViewById(R.id.toot_text).onCreateInputConnection(info);
			return info.contentMimeTypes;
		});
	}

	private int attachmentCount(ComposeFragment compose){
		return onMain(()->((ViewGroup) compose.getView().findViewById(R.id.attachments)).getChildCount());
	}

	private void awaitAttachmentCount(ComposeFragment compose, int expected){
		await(expected+" attachments", ()->attachmentCount(compose)==expected ? Boolean.TRUE : null);
	}

	/** Waits for the attachment to go through local checks to the server and fail there, as the domain does not exist. */
	private void awaitUploadFailed(ComposeFragment compose, int index){
		String failed=context.getString(R.string.upload_failed);
		await("the upload error", ()->onMain(()->{
			View thumb=((ViewGroup) compose.getView().findViewById(R.id.attachments)).getChildAt(index);
			TextView title=thumb.findViewById(R.id.title);
			return failed.contentEquals(title.getText()) ? Boolean.TRUE : null;
		}));
	}

	private void closeScenario(){
		scenario.close();
		scenario=null;
		removeTestAccount();
	}

	private void removeTestAccount(){
		instrumentation.runOnMainSync(()->{
			if(AccountSessionManager.getInstance().tryGetAccount(ACCOUNT_ID)!=null)
				AccountSessionManager.getInstance().removeAccount(ACCOUNT_ID);
		});
	}

	private Uri createFile(String name, Bitmap.CompressFormat format) throws IOException{
		File file=new File(context.getCacheDir(), name);
		try(FileOutputStream out=new FileOutputStream(file)){
			if(format!=null){
				Bitmap bitmap=Bitmap.createBitmap(16, 16, Bitmap.Config.ARGB_8888);
				bitmap.eraseColor(Color.GRAY);
				assertTrue(bitmap.compress(format, 90, out));
			}else{
				out.write(new byte[]{0, 1, 2, 3});
			}
		}
		files.add(file);
		return UiUtils.getFileProviderUri(context, file);
	}

	private <T> T onMain(Supplier<T> action){
		AtomicReference<T> result=new AtomicReference<>();
		instrumentation.runOnMainSync(()->result.set(action.get()));
		return result.get();
	}

	private <T> T await(String what, Supplier<T> condition){
		long deadline=System.currentTimeMillis()+TIMEOUT_MS;
		while(System.currentTimeMillis()<deadline){
			instrumentation.waitForIdleSync();
			T value=condition.get();
			if(value!=null)
				return value;
			try{
				Thread.sleep(100);
			}catch(InterruptedException x){
				throw new AssertionError(x);
			}
		}
		throw new AssertionError("timed out waiting for "+what);
	}
}
