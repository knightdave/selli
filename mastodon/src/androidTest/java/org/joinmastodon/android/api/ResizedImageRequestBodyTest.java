package org.joinmastodon.android.api;

import static org.junit.Assert.*;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.net.Uri;

import org.joinmastodon.android.ui.utils.UiUtils;
import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import okio.Buffer;
import okio.ByteString;

/**
 * OkHttp writes a request body again when it retries the request, for example after a stale connection or a reset
 * stream. Every write of an image upload must therefore send the same complete image.
 */
@RunWith(AndroidJUnit4.class)
public class ResizedImageRequestBodyTest{
	/** What ComposeMediaViewController passes for images. */
	private static final int MAX_SIZE=2_073_600;

	private final Context context=InstrumentationRegistry.getInstrumentation().getTargetContext();
	private final List<File> files=new ArrayList<>();

	@After
	public void tearDown(){
		for(File f:files)
			f.delete();
	}

	@Test
	public void resizedJpegCanBeWrittenAgain() throws IOException{
		Uri uri=createImage("photo.jpg", 4032, 3024, Bitmap.CompressFormat.JPEG);
		ResizedImageRequestBody body=new ResizedImageRequestBody(uri, MAX_SIZE, null);
		ByteString first=write(body), second=write(body);
		assertEquals(body.contentLength(), first.size());
		assertEquals(first, second);
		assertEquals("image/jpeg", body.contentType().toString());
		assertResized(first);
	}

	@Test
	public void resizedPngCanBeWrittenAgain() throws IOException{
		Uri uri=createImage("image.png", 2400, 1080, Bitmap.CompressFormat.PNG);
		ResizedImageRequestBody body=new ResizedImageRequestBody(uri, MAX_SIZE, null);
		ByteString first=write(body), second=write(body);
		assertEquals(body.contentLength(), first.size());
		assertEquals(first, second);
		assertEquals("image/png", body.contentType().toString());
		assertResized(first);
	}

	@Test
	public void imageWithinTheLimitIsSentAsIsEveryTime() throws IOException{
		Uri uri=createImage("small.jpg", 1600, 1200, Bitmap.CompressFormat.JPEG);
		ResizedImageRequestBody body=new ResizedImageRequestBody(uri, MAX_SIZE, null);
		ByteString first=write(body), second=write(body);
		assertEquals(files.get(0).length(), first.size());
		assertEquals(first, second);
	}

	private static ByteString write(ResizedImageRequestBody body) throws IOException{
		Buffer buffer=new Buffer();
		body.writeTo(buffer);
		return buffer.readByteString();
	}

	private static void assertResized(ByteString image){
		BitmapFactory.Options opts=new BitmapFactory.Options();
		opts.inJustDecodeBounds=true;
		byte[] bytes=image.toByteArray();
		BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
		assertTrue("decodable", opts.outWidth>0 && opts.outHeight>0);
		assertTrue("resized to at most "+MAX_SIZE+" pixels, got "+opts.outWidth+"x"+opts.outHeight, opts.outWidth*opts.outHeight<=MAX_SIZE*1.01);
	}

	private Uri createImage(String name, int width, int height, Bitmap.CompressFormat format) throws IOException{
		File file=new File(context.getCacheDir(), name);
		Bitmap bitmap=Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
		bitmap.eraseColor(Color.rgb(120, 140, 160));
		try(FileOutputStream out=new FileOutputStream(file)){
			assertTrue(bitmap.compress(format, 90, out));
		}
		files.add(file);
		return UiUtils.getFileProviderUri(context, file);
	}
}
